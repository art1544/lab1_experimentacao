"""Execucao encadeada de coleta, analise e geracao de graficos.

Atalho para reproduzir o laboratorio inteiro em um comando so.

Uso:
    python -m src.pipeline --limit 1000
    python -m src.pipeline --limit 100 --pular-coleta
"""

from __future__ import annotations

import argparse
import sys
import time

from . import analyze, collect_repos, config, plots


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Roda coleta, analise e graficos em sequencia."
    )
    parser.add_argument(
        "--limit", type=int, default=config.SEARCH_RESULT_HARD_LIMIT,
        help="quantidade de repositorios a coletar (padrao: 1000)",
    )
    parser.add_argument(
        "--page-size", type=int, default=config.DEFAULT_PAGE_SIZE,
        help="repositorios por requisicao",
    )
    parser.add_argument(
        "--resume", action="store_true", help="retoma a coleta do ultimo checkpoint"
    )
    parser.add_argument(
        "--pular-coleta",
        action="store_true",
        help="reaproveita o CSV ja existente e roda apenas analise e graficos",
    )
    args = parser.parse_args(argv)

    inicio = time.monotonic()

    if not args.pular_coleta:
        _etapa("1/3  Coleta dos repositorios")
        codigo = collect_repos.main(
            [
                "--limit", str(args.limit),
                "--page-size", str(args.page_size),
                *(["--resume"] if args.resume else []),
            ]
        )
        if codigo != 0:
            return codigo
    else:
        _etapa("1/3  Coleta pulada (reaproveitando o CSV existente)")

    _etapa("2/3  Analise estatistica")
    analyze.run()

    _etapa("3/3  Geracao dos graficos")
    plots.run()

    print(f"\nPipeline concluido em {time.monotonic() - inicio:.1f}s.")
    print(f"Relatorio de resultados: {config.RESULTS_DIR / 'RESULTADOS.md'}")
    return 0


def _etapa(titulo: str) -> None:
    print(f"\n{'=' * 70}\n{titulo}\n{'=' * 70}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
