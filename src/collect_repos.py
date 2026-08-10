"""Coleta dos repositorios mais populares do GitHub (Lab01S01 e Lab01S02).

Executa a consulta GraphQL paginada, grava cada pagina em disco assim que ela
chega e, ao final, produz dois arquivos:

* ``data/raw/repositories.jsonl``      - resposta bruta, um repositorio por linha
* ``data/processed/repositories.csv``  - tabela plana com as metricas derivadas

A gravacao incremental somada ao arquivo de checkpoint permite interromper e
retomar a coleta sem perder o que ja foi baixado, o que importa porque a
coleta completa faz dezenas de requisicoes autenticadas.

Uso:
    python -m src.collect_repos --limit 100      # Lab01S01
    python -m src.collect_repos --limit 1000     # Lab01S02
    python -m src.collect_repos --limit 1000 --resume
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config, metrics, queries
from .github_client import GitHubAPIError, GitHubGraphQLClient, build_client

MIN_PAGE_SIZE = 5


# --------------------------------------------------------------------------- #
# Estado da coleta
# --------------------------------------------------------------------------- #


def load_checkpoint() -> dict[str, Any] | None:
    if not config.CHECKPOINT_FILE.exists():
        return None
    try:
        with config.CHECKPOINT_FILE.open(encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError:
        return None


def save_checkpoint(cursor: str | None, collected: int, limit: int) -> None:
    payload = {
        "cursor": cursor,
        "collected": collected,
        "limit": limit,
        "search_query": config.SEARCH_QUERY,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    config.CHECKPOINT_FILE.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def load_existing_records() -> list[dict[str, Any]]:
    """Le os registros ja baixados em execucoes anteriores."""
    if not config.RAW_JSONL.exists():
        return []
    records: list[dict[str, Any]] = []
    with config.RAW_JSONL.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def reset_state() -> None:
    for path in (config.RAW_JSONL, config.CHECKPOINT_FILE):
        path.unlink(missing_ok=True)


# --------------------------------------------------------------------------- #
# Laco de paginacao
# --------------------------------------------------------------------------- #


def fetch_page(
    client: GitHubGraphQLClient, page_size: int, cursor: str | None
) -> dict[str, Any]:
    """Busca uma pagina da consulta de busca de repositorios."""
    data = client.execute(
        queries.SEARCH_REPOSITORIES,
        {
            "searchQuery": config.SEARCH_QUERY,
            "pageSize": page_size,
            "cursor": cursor,
        },
    )
    return data["search"]


def collect(
    limit: int,
    page_size: int,
    resume: bool,
    verbose: bool = True,
) -> list[dict[str, Any]]:
    """Percorre a busca paginada ate reunir ``limit`` repositorios."""
    config.ensure_directories()

    if limit > config.SEARCH_RESULT_HARD_LIMIT:
        raise SystemExit(
            f"A API de busca do GitHub devolve no maximo "
            f"{config.SEARCH_RESULT_HARD_LIMIT} resultados por expressao de busca; "
            f"{limit} e inatingivel com uma unica consulta."
        )

    client = build_client(verbose=verbose)

    cursor: str | None = None
    records: list[dict[str, Any]] = []

    if resume:
        checkpoint = load_checkpoint()
        records = load_existing_records()
        if checkpoint and records:
            cursor = checkpoint.get("cursor")
            records = records[:limit]
            print(
                f"Retomando coleta: {len(records)} repositorios ja gravados.",
                flush=True,
            )
        else:
            print("Nada para retomar; iniciando coleta do zero.", flush=True)
            reset_state()
    else:
        reset_state()

    collected_at = datetime.now(timezone.utc).isoformat()
    started = time.monotonic()
    total_available: int | None = None
    current_page_size = page_size

    jsonl = config.RAW_JSONL.open("a", encoding="utf-8")
    try:
        while len(records) < limit:
            remaining = limit - len(records)
            request_size = max(1, min(current_page_size, remaining))

            try:
                search = fetch_page(client, request_size, cursor)
            except GitHubAPIError as exc:
                # Paginas grandes demais fazem o servidor devolver 502/timeout.
                # Reduzir a pagina pela metade costuma destravar a coleta.
                if current_page_size > MIN_PAGE_SIZE:
                    current_page_size = max(MIN_PAGE_SIZE, current_page_size // 2)
                    print(
                        f"  ! pagina reduzida para {current_page_size} itens "
                        f"apos falha: {exc}",
                        flush=True,
                    )
                    continue
                raise

            if total_available is None:
                total_available = int(search.get("repositoryCount") or 0)
                print(
                    f"Busca '{config.SEARCH_QUERY}' -> "
                    f"{total_available:,} repositorios elegiveis; "
                    f"coletando os {limit} primeiros.".replace(",", "."),
                    flush=True,
                )

            nodes = [node for node in (search.get("nodes") or []) if node]
            for node in nodes:
                if len(records) >= limit:
                    break
                record = metrics.flatten_repository(node, len(records) + 1, collected_at)
                records.append(record)
                jsonl.write(json.dumps(record, ensure_ascii=False) + "\n")
            jsonl.flush()

            page_info = search.get("pageInfo") or {}
            cursor = page_info.get("endCursor")
            save_checkpoint(cursor, len(records), limit)

            elapsed = time.monotonic() - started
            print(
                f"  {len(records):>4}/{limit} repositorios "
                f"({elapsed:5.1f}s, {client.request_count} requisicoes, "
                f"{client.last_rate_limit.describe()})",
                flush=True,
            )

            if not page_info.get("hasNextPage"):
                print(
                    "A busca acabou antes de atingir o limite pedido.", flush=True
                )
                break

            if client.last_rate_limit.remaining and client.last_rate_limit.remaining < 10:
                print(
                    "  ! orcamento de requisicoes quase esgotado; "
                    "aguardando 60s antes de continuar.",
                    flush=True,
                )
                time.sleep(60)
    finally:
        jsonl.close()

    duration = time.monotonic() - started
    print(
        f"\nColeta concluida: {len(records)} repositorios em {duration:.1f}s "
        f"({client.request_count} requisicoes HTTP).",
        flush=True,
    )
    return records


# --------------------------------------------------------------------------- #
# Gravacao das tabelas
# --------------------------------------------------------------------------- #


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: tuple[str, ...]) -> None:
    """Grava uma lista de dicionarios em CSV com codificacao UTF-8 com BOM.

    O BOM garante que planilhas do Excel em portugues abram os acentos
    corretamente, sem afetar a leitura por bibliotecas de analise.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def build_outputs(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deriva as metricas e grava os CSVs bruto e processado."""
    reference = metrics.load_popular_languages()
    enriched = metrics.enrich_all(records, reference=reference)

    raw_csv = config.DATA_RAW / "repositories_raw.csv"
    write_csv(raw_csv, records, metrics.RAW_FIELDS)
    write_csv(config.REPOSITORIES_CSV, enriched, metrics.PROCESSED_FIELDS)

    print(f"Tabela bruta ......: {raw_csv}")
    print(f"Tabela processada .: {config.REPOSITORIES_CSV}")
    print(
        f"Fonte de linguagens populares: {reference['fonte']} "
        f"(consultado em {reference['consultado_em']})"
    )
    return enriched


# --------------------------------------------------------------------------- #
# Linha de comando
# --------------------------------------------------------------------------- #


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Coleta os repositorios mais populares do GitHub via GraphQL.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=config.SEARCH_RESULT_HARD_LIMIT,
        help="quantidade de repositorios a coletar (padrao: 1000)",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=config.DEFAULT_PAGE_SIZE,
        help=f"repositorios por requisicao (padrao: {config.DEFAULT_PAGE_SIZE}, maximo: 100)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="continua a partir do ultimo checkpoint em vez de recomecar",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="reduz as mensagens de progresso",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if not 1 <= args.page_size <= 100:
        print("--page-size deve estar entre 1 e 100.", file=sys.stderr)
        return 2

    try:
        records = collect(
            limit=args.limit,
            page_size=args.page_size,
            resume=args.resume,
            verbose=not args.quiet,
        )
    except (GitHubAPIError, RuntimeError) as exc:
        print(f"\nErro na coleta: {exc}", file=sys.stderr)
        return 1

    if not records:
        print("Nenhum repositorio coletado.", file=sys.stderr)
        return 1

    build_outputs(records)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
