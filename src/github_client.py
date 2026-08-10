"""Cliente GraphQL proprio para a API do GitHub.

Escrito sobre a biblioteca padrao (``urllib.request``), sem nenhuma dependencia
externa e sem nenhum cliente pronto da API do GitHub, conforme exigido pelo
enunciado do laboratorio. O modulo cuida de:

* montagem e envio da requisicao HTTP POST com o documento GraphQL;
* autenticacao via token pessoal;
* nova tentativa com espera exponencial para falhas transitorias
  (5xx, tempo limite, limite secundario de requisicoes);
* leitura da janela de limite de requisicoes devolvida pela propria API.
"""

from __future__ import annotations

import gzip
import json
import random
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from . import config


class GitHubAPIError(RuntimeError):
    """Falha definitiva na comunicacao com a API do GitHub."""


class GitHubTransientError(GitHubAPIError):
    """Falha temporaria: vale a pena repetir a requisicao."""


#: Tipos de erro GraphQL que o GitHub devolve com HTTP 200 mas que, na pratica,
#: representam instabilidade momentanea e devem ser repetidos.
_RETRYABLE_GRAPHQL_TYPES = {"RATE_LIMITED", "SERVICE_UNAVAILABLE", "TIMEOUT"}

_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


@dataclass
class RateLimitStatus:
    """Fotografia do orcamento de requisicoes informado pela API."""

    limit: int = 0
    cost: int = 0
    remaining: int = 0
    reset_at: str = ""

    def describe(self) -> str:
        return (
            f"custo={self.cost} restante={self.remaining}/{self.limit} "
            f"renova_em={self.reset_at or 'n/d'}"
        )


@dataclass
class GitHubGraphQLClient:
    """Executa documentos GraphQL contra ``https://api.github.com/graphql``."""

    token: str
    url: str = config.GITHUB_GRAPHQL_URL
    timeout: int = config.DEFAULT_TIMEOUT
    max_retries: int = config.MAX_RETRIES
    verbose: bool = True

    request_count: int = field(default=0, init=False)
    last_rate_limit: RateLimitStatus = field(
        default_factory=RateLimitStatus, init=False
    )

    # ----------------------------------------------------------------- #
    # API publica
    # ----------------------------------------------------------------- #

    def execute(
        self, query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Envia uma consulta e devolve o conteudo do campo ``data``.

        Repete automaticamente falhas transitorias ate ``max_retries`` vezes,
        com espera exponencial e um componente aleatorio para evitar rajadas.
        """
        payload = json.dumps(
            {"query": query, "variables": variables or {}}
        ).encode("utf-8")

        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                body = self._post(payload)
                data = self._unwrap(body)
                self._remember_rate_limit(data)
                return data
            except GitHubTransientError as exc:
                last_error = exc
                if attempt == self.max_retries:
                    break
                delay = self._backoff_delay(attempt, exc)
                self._log(
                    f"  ! tentativa {attempt}/{self.max_retries} falhou "
                    f"({exc}); nova tentativa em {delay:.1f}s"
                )
                time.sleep(delay)

        raise GitHubAPIError(
            f"a requisicao falhou apos {self.max_retries} tentativas: {last_error}"
        )

    # ----------------------------------------------------------------- #
    # Camada HTTP
    # ----------------------------------------------------------------- #

    def _post(self, payload: bytes) -> dict[str, Any]:
        request = urllib.request.Request(
            self.url,
            data=payload,
            method="POST",
            headers={
                "Authorization": f"bearer {self.token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
                "User-Agent": config.USER_AGENT,
            },
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                self.request_count += 1
                raw = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8"))

        except urllib.error.HTTPError as exc:
            detail = self._read_error_body(exc)
            if exc.code in _RETRYABLE_STATUS:
                wait_hint = self._server_wait_hint(exc)
                raise GitHubTransientError(
                    f"HTTP {exc.code}{wait_hint} {detail}".strip()
                ) from exc
            if exc.code == 401:
                raise GitHubAPIError(
                    "HTTP 401: token invalido ou expirado. Gere um novo token "
                    "pessoal com escopo public_repo."
                ) from exc
            if exc.code == 403:
                # O GitHub sinaliza o limite secundario de requisicoes com 403
                # acompanhado de Retry-After: nesse caso e so esperar. Um 403
                # sem esse cabecalho e permissao insuficiente, e repetir nao
                # adianta.
                wait_hint = self._server_wait_hint(exc)
                if wait_hint:
                    raise GitHubTransientError(
                        f"HTTP 403 (limite secundario de requisicoes){wait_hint}"
                    ) from exc
                raise GitHubAPIError(
                    f"HTTP 403: acesso negado. Verifique os escopos do token. {detail}"
                ) from exc
            raise GitHubAPIError(f"HTTP {exc.code}: {detail}") from exc

        except urllib.error.URLError as exc:
            raise GitHubTransientError(f"falha de rede: {exc.reason}") from exc
        except TimeoutError as exc:
            raise GitHubTransientError("tempo limite excedido") from exc
        except json.JSONDecodeError as exc:
            raise GitHubTransientError(f"resposta nao e JSON valido: {exc}") from exc

    # ----------------------------------------------------------------- #
    # Tratamento da resposta GraphQL
    # ----------------------------------------------------------------- #

    @staticmethod
    def _unwrap(body: dict[str, Any]) -> dict[str, Any]:
        """Valida o envelope GraphQL e devolve o campo ``data``."""
        errors = body.get("errors") or []
        if errors:
            types = {str(err.get("type", "")).upper() for err in errors}
            messages = "; ".join(
                str(err.get("message", err)) for err in errors[:3]
            )
            if types & _RETRYABLE_GRAPHQL_TYPES:
                raise GitHubTransientError(f"erro GraphQL temporario: {messages}")
            # Uma resposta parcial ainda e util: o GitHub devolve dados junto
            # com erros pontuais (por exemplo, repositorio removido no meio da
            # pagina). Nesse caso seguimos com o que veio.
            if body.get("data") is None:
                raise GitHubAPIError(f"erro GraphQL: {messages}")

        data = body.get("data")
        if data is None:
            raise GitHubTransientError("resposta sem o campo 'data'")
        return data

    def _remember_rate_limit(self, data: dict[str, Any]) -> None:
        info = data.get("rateLimit")
        if not isinstance(info, dict):
            return
        self.last_rate_limit = RateLimitStatus(
            limit=int(info.get("limit") or 0),
            cost=int(info.get("cost") or 0),
            remaining=int(info.get("remaining") or 0),
            reset_at=str(info.get("resetAt") or ""),
        )

    # ----------------------------------------------------------------- #
    # Auxiliares
    # ----------------------------------------------------------------- #

    @staticmethod
    def _read_error_body(exc: urllib.error.HTTPError) -> str:
        try:
            raw = exc.read()
            if exc.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            text = raw.decode("utf-8", errors="replace").strip()
        except Exception:  # noqa: BLE001 - corpo de erro e melhor esforco
            return ""
        return text[:300]

    @staticmethod
    def _server_wait_hint(exc: urllib.error.HTTPError) -> str:
        retry_after = exc.headers.get("Retry-After")
        if retry_after:
            return f" (Retry-After: {retry_after}s)"
        return ""

    def _backoff_delay(self, attempt: int, exc: Exception) -> float:
        """Espera exponencial com dispersao aleatoria, limitada a 60s."""
        hinted = self._extract_retry_after(str(exc))
        if hinted is not None:
            return min(hinted + 1.0, 90.0)
        base = config.BACKOFF_BASE_SECONDS ** attempt
        return min(base + random.uniform(0, 1.5), 60.0)

    @staticmethod
    def _extract_retry_after(message: str) -> float | None:
        marker = "Retry-After: "
        if marker not in message:
            return None
        tail = message.split(marker, 1)[1]
        digits = ""
        for char in tail:
            if char.isdigit():
                digits += char
            else:
                break
        return float(digits) if digits else None

    def _log(self, message: str) -> None:
        if self.verbose:
            print(message, flush=True)


def build_client(verbose: bool = True) -> GitHubGraphQLClient:
    """Instancia o cliente ja autenticado com o token do ambiente."""
    return GitHubGraphQLClient(token=config.get_token(), verbose=verbose)
