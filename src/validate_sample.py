"""Validacao das metricas em uma amostra pequena (Lab01S01).

O enunciado pede que cada integrante teste a extracao da sua parte em uma
amostra de 5 a 10 repositorios antes de integrar ao script do grupo. Este
modulo faz essa checagem de duas formas:

* ``--fonte api``  (padrao) consulta a API e valida o que acabou de chegar;
* ``--fonte csv``  revalida o arquivo ja coletado, sem gastar requisicoes.

As regras verificadas sao invariantes que precisam valer sempre; se alguma
falhar, o dado esta errado e a analise em cima dele tambem estaria.

Uso:
    python -m src.validate_sample
    python -m src.validate_sample --tamanho 10
    python -m src.validate_sample --fonte csv
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from typing import Any, Callable

from . import config, metrics, queries
from .github_client import GitHubAPIError, build_client

Regra = tuple[str, str, Callable[[dict[str, Any]], bool]]


# --------------------------------------------------------------------------- #
# Regras de validacao, agrupadas pela RQ que cada uma protege
# --------------------------------------------------------------------------- #


def build_rules(now: datetime) -> list[Regra]:
    return [
        (
            "geral",
            "identificacao presente (name_with_owner e url)",
            lambda r: bool(r.get("name_with_owner")) and bool(r.get("url")),
        ),
        (
            "RQ01",
            "data de criacao presente e anterior a agora",
            lambda r: _is_past_date(r.get("created_at"), now),
        ),
        (
            "RQ01",
            "idade calculada e positiva",
            lambda r: (r.get("age_days") or -1) > 0,
        ),
        (
            "RQ02",
            "pull requests aceitas nao negativas",
            lambda r: _is_non_negative(r.get("merged_pull_requests")),
        ),
        (
            "RQ02",
            "aceitas nunca superam o total de pull requests",
            lambda r: _lte(r.get("merged_pull_requests"), r.get("total_pull_requests")),
        ),
        (
            "RQ03",
            "total de releases nao negativo",
            lambda r: _is_non_negative(r.get("releases")),
        ),
        (
            "RQ04",
            "data de atualizacao presente e anterior a agora",
            lambda r: _is_past_date(r.get("updated_at"), now),
        ),
        (
            "RQ04",
            "atualizacao nunca anterior a criacao",
            lambda r: _date_order(r.get("created_at"), r.get("updated_at")),
        ),
        (
            "RQ05",
            "linguagem primaria e texto ou ausencia declarada",
            lambda r: r.get("primary_language") is None
            or isinstance(r.get("primary_language"), str),
        ),
        (
            "RQ06",
            "issues fechadas mais abertas igualam o total",
            lambda r: _sum_matches(
                r.get("closed_issues"), r.get("open_issues"), r.get("total_issues")
            ),
        ),
        (
            "RQ06",
            "razao de issues fechadas entre 0 e 1 (ou ausente sem issues)",
            lambda r: _ratio_in_range(r.get("closed_issues_ratio"), r.get("total_issues")),
        ),
        (
            "geral",
            "contagem de estrelas positiva",
            lambda r: (r.get("stars") or 0) > 0,
        ),
    ]


def _is_past_date(value: Any, now: datetime) -> bool:
    parsed = metrics.parse_iso(value) if isinstance(value, str) else None
    return parsed is not None and parsed <= now


def _is_non_negative(value: Any) -> bool:
    return isinstance(value, (int, float)) and value >= 0


def _lte(smaller: Any, larger: Any) -> bool:
    if smaller is None or larger is None:
        return True
    return smaller <= larger


def _date_order(earlier: Any, later: Any) -> bool:
    first = metrics.parse_iso(earlier) if isinstance(earlier, str) else None
    second = metrics.parse_iso(later) if isinstance(later, str) else None
    if first is None or second is None:
        return False
    return first <= second


def _sum_matches(closed: Any, opened: Any, total: Any) -> bool:
    if None in (closed, opened, total):
        return True
    return closed + opened == total


def _ratio_in_range(ratio: Any, total_issues: Any) -> bool:
    if not total_issues:
        return ratio is None
    return isinstance(ratio, (int, float)) and 0.0 <= ratio <= 1.0


# --------------------------------------------------------------------------- #
# Origens da amostra
# --------------------------------------------------------------------------- #


def sample_from_api(size: int) -> list[dict[str, Any]]:
    client = build_client()
    data = client.execute(
        queries.SEARCH_REPOSITORIES,
        {"searchQuery": config.SEARCH_QUERY, "pageSize": size, "cursor": None},
    )
    nodes = [node for node in (data["search"].get("nodes") or []) if node]
    collected_at = datetime.now(timezone.utc).isoformat()
    print(f"Amostra de {len(nodes)} repositorios obtida da API "
          f"({client.last_rate_limit.describe()}).\n")
    return [
        metrics.flatten_repository(node, index + 1, collected_at)
        for index, node in enumerate(nodes)
    ]


def sample_from_csv(size: int) -> list[dict[str, Any]]:
    path = config.DATA_RAW / "repositories_raw.csv"
    if not path.exists():
        raise SystemExit(
            f"Arquivo nao encontrado: {path}\n"
            "Rode a coleta antes, ou use --fonte api."
        )

    numeric = {
        "rank", "stars", "forks", "disk_usage_kb", "merged_pull_requests",
        "total_pull_requests", "releases", "total_issues", "closed_issues",
        "open_issues",
    }

    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for index, row in enumerate(csv.DictReader(handle)):
            if index >= size:
                break
            record: dict[str, Any] = {}
            for key, value in row.items():
                if key in numeric:
                    record[key] = int(value) if value not in ("", None) else None
                elif value == "":
                    record[key] = None
                else:
                    record[key] = value
            rows.append(record)

    print(f"Amostra de {len(rows)} repositorios lida de {path.name}.\n")
    return rows


# --------------------------------------------------------------------------- #
# Execucao
# --------------------------------------------------------------------------- #


def run(size: int, source: str) -> bool:
    now = datetime.now(timezone.utc)
    raw = sample_from_api(size) if source == "api" else sample_from_csv(size)
    if not raw:
        print("Amostra vazia.")
        return False

    reference = metrics.load_popular_languages()
    records = metrics.enrich_all(raw, reference=reference, now=now)
    rules = build_rules(now)

    # ---- conferencia manual: valores por repositorio --------------------- #
    print("Valores extraidos (confira alguns contra a pagina do repositorio):\n")
    header = (
        f"{'#':>2}  {'Repositorio':<32} {'Idade':>7} {'PRs':>7} {'Rel':>5} "
        f"{'Atu.(d)':>8} {'Issues':>7} {'Fech.':>6} {'Linguagem':<14}"
    )
    print(header)
    print("-" * len(header))
    for record in records:
        print(
            f"{record['rank']:>2}  {str(record['name_with_owner'])[:32]:<32} "
            f"{_num(record['age_years'], 1):>7} "
            f"{_num(record['merged_pull_requests'], 0):>7} "
            f"{_num(record['releases'], 0):>5} "
            f"{_num(record['days_since_update'], 1):>8} "
            f"{_num(record['total_issues'], 0):>7} "
            f"{_num(record['closed_issues_ratio'], 2):>6} "
            f"{str(record['language_label'])[:14]:<14}"
        )

    # ---- invariantes ------------------------------------------------------ #
    print("\nRegras de consistencia:\n")
    all_passed = True
    for rq, description, check in rules:
        failures = [
            record["name_with_owner"] for record in records if not _safe(check, record)
        ]
        status = "OK  " if not failures else "FALHA"
        print(f"  [{status}] {rq:<6} {description}")
        if failures:
            all_passed = False
            for name in failures[:5]:
                print(f"           -> {name}")
            if len(failures) > 5:
                print(f"           -> e mais {len(failures) - 5} repositorio(s)")

    # ---- cobertura dos campos -------------------------------------------- #
    print("\nCobertura dos campos na amostra:\n")
    for field in metrics.PROCESSED_FIELDS:
        preenchidos = sum(
            1 for record in records if record.get(field) not in (None, "")
        )
        if preenchidos < len(records):
            print(
                f"  {field:<26} {preenchidos}/{len(records)} preenchidos "
                f"({len(records) - preenchidos} ausente(s))"
            )

    print(
        "\nResultado: "
        + ("todas as regras passaram." if all_passed else "ha regras violadas acima.")
    )
    return all_passed


def _safe(check: Callable[[dict[str, Any]], bool], record: dict[str, Any]) -> bool:
    try:
        return bool(check(record))
    except (TypeError, ValueError):
        return False


def _num(value: Any, decimals: int) -> str:
    if value is None:
        return "-"
    return f"{float(value):.{decimals}f}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Valida as metricas em uma amostra pequena de repositorios.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--tamanho", type=int, default=8, help="tamanho da amostra (padrao: 8)"
    )
    parser.add_argument(
        "--fonte",
        choices=("api", "csv"),
        default="api",
        help="de onde vem a amostra (padrao: api)",
    )
    args = parser.parse_args(argv)

    if not 1 <= args.tamanho <= 100:
        print("--tamanho deve estar entre 1 e 100.")
        return 2

    try:
        ok = run(args.tamanho, args.fonte)
    except (GitHubAPIError, RuntimeError) as exc:
        print(f"\nErro: {exc}")
        return 1
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
