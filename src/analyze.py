"""Analise estatistica das sete questoes de pesquisa (Lab01S03).

Le ``data/processed/repositories.csv``, calcula as estatisticas de cada RQ,
grava uma tabela CSV por questao em ``results/tables/`` e monta o arquivo
``results/RESULTADOS.md`` com os numeros ja confrontados com as hipoteses
informais registradas antes da analise.

Uso:
    python -m src.analyze
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from . import config, metrics
from .nonparametric import mann_whitney_u

#: Numero minimo de repositorios para que uma linguagem entre nas comparacoes
#: por linguagem da RQ07. Abaixo disso a mediana e ruido.
MIN_REPOS_PER_LANGUAGE = 10

#: Quantidade de linguagens exibidas nas tabelas e graficos por linguagem.
TOP_LANGUAGES = 10


# --------------------------------------------------------------------------- #
# Hipoteses informais (registradas antes de olhar os dados)
# --------------------------------------------------------------------------- #


@dataclass
class Hypothesis:
    """Hipotese informal com o criterio numerico que a torna verificavel."""

    rq: str
    question: str
    metric: str
    statement: str
    criterion: str
    test: Callable[[dict[str, Any]], bool]
    observed: Callable[[dict[str, Any]], str]

    def evaluate(self, results: dict[str, Any]) -> dict[str, str]:
        try:
            confirmed = bool(self.test(results))
            observed = self.observed(results)
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            return {"veredito": "nao avaliada", "observado": "dados insuficientes"}
        return {
            "veredito": "confirmada" if confirmed else "refutada",
            "observado": observed,
        }


def build_hypotheses() -> list[Hypothesis]:
    """Hipoteses informais do grupo, uma por questao de pesquisa."""
    return [
        Hypothesis(
            rq="RQ01",
            question="Sistemas populares sao maduros/antigos?",
            metric="Idade do repositorio, em anos",
            statement=(
                "Sim. Popularidade no GitHub e cumulativa: estrelas so se acumulam "
                "com o tempo, entao esperamos que a maioria dos repositorios do topo "
                "tenha varios anos de existencia."
            ),
            criterion="Idade mediana maior ou igual a 5 anos.",
            test=lambda r: r["rq01"]["median"] >= 5,
            observed=lambda r: f"{_pt(r['rq01']['median'], 2)} anos (mediana)",
        ),
        Hypothesis(
            rq="RQ02",
            question="Sistemas populares recebem muita contribuicao externa?",
            metric="Total de pull requests aceitas (estado MERGED)",
            statement=(
                "Sim. Projetos muito visiveis atraem colaboradores de fora da equipe "
                "principal, o que deve se traduzir em centenas de pull requests aceitas."
            ),
            criterion="Mediana de pull requests aceitas maior ou igual a 500.",
            test=lambda r: r["rq02"]["median"] >= 500,
            observed=lambda r: f"{_pt(r['rq02']['median'], 1)} pull requests (mediana)",
        ),
        Hypothesis(
            rq="RQ03",
            question="Sistemas populares lancam releases com frequencia?",
            metric="Total de releases",
            statement=(
                "Sim, mas com ressalva: parte dos repositorios populares e de conteudo "
                "(listas, tutoriais, colecoes de exercicios) e nao versiona entregas. "
                "Ainda assim, esperamos uma mediana compativel com pelo menos um "
                "lancamento por ano de vida."
            ),
            criterion="Mediana de releases maior ou igual a 10.",
            test=lambda r: r["rq03"]["median"] >= 10,
            observed=lambda r: f"{_pt(r['rq03']['median'], 1)} releases (mediana)",
        ),
        Hypothesis(
            rq="RQ04",
            question="Sistemas populares sao atualizados com frequencia?",
            metric="Dias desde a ultima atualizacao",
            statement=(
                "Sim. Um projeto no topo do ranking tende a ter comunidade ativa, "
                "com alteracoes registradas na ultima semana."
            ),
            criterion="Mediana de dias desde a ultima atualizacao menor ou igual a 7.",
            test=lambda r: r["rq04"]["median"] <= 7,
            observed=lambda r: f"{_pt(r['rq04']['median'], 2)} dias (mediana)",
        ),
        Hypothesis(
            rq="RQ05",
            question="Sistemas populares sao escritos nas linguagens mais populares?",
            metric="Linguagem primaria do repositorio",
            statement=(
                "Sim. Espera-se forte concentracao nas linguagens do topo do Octoverse, "
                "sobretudo JavaScript, TypeScript e Python."
            ),
            criterion=(
                "Pelo menos 60% dos repositorios usam uma das dez linguagens mais "
                "populares segundo a fonte de referencia adotada."
            ),
            test=lambda r: r["rq05"]["popular_share"] >= 0.60,
            observed=lambda r: (
                f"{_pt(r['rq05']['popular_share'] * 100, 1)}% dos repositorios "
                f"em linguagens do top 10"
            ),
        ),
        Hypothesis(
            rq="RQ06",
            question="Sistemas populares possuem alto percentual de issues fechadas?",
            metric="Razao entre issues fechadas e total de issues",
            statement=(
                "Sim. Projetos maduros costumam ter processo de triagem e fecham a "
                "maior parte das issues, inclusive por inatividade."
            ),
            criterion="Razao mediana maior ou igual a 0,80.",
            test=lambda r: r["rq06"]["median"] >= 0.80,
            observed=lambda r: f"razao mediana de {_pt(r['rq06']['median'], 4)}",
        ),
        Hypothesis(
            rq="RQ07",
            question=(
                "Sistemas nas linguagens mais populares recebem mais contribuicao "
                "externa, lancam mais releases e sao atualizados com mais frequencia?"
            ),
            metric="RQ02, RQ03 e RQ04 segmentadas por linguagem primaria",
            statement=(
                "Sim para contribuicao externa e atualizacao: mais desenvolvedores na "
                "linguagem significa mais gente capaz de abrir pull request. Para "
                "releases a expectativa e mais fraca, porque a pratica de versionar "
                "depende mais do ecossistema de pacotes do que da popularidade."
            ),
            criterion=(
                "As tres medianas do grupo 'linguagens populares' sao mais favoraveis "
                "que as do grupo 'demais linguagens' (mais pull requests, mais releases "
                "e menos dias desde a ultima atualizacao)."
            ),
            test=lambda r: (
                r["rq07"]["comparison"]["merged_pull_requests"]["favors_popular"]
                and r["rq07"]["comparison"]["releases"]["favors_popular"]
                and r["rq07"]["comparison"]["days_since_update"]["favors_popular"]
            ),
            observed=lambda r: "; ".join(
                f"{item['label']}: {_pt(item['median_popular'], 2)} vs "
                f"{_pt(item['median_other'], 2)}"
                for item in r["rq07"]["comparison"].values()
            ),
        ),
    ]


# --------------------------------------------------------------------------- #
# Carga e caracterizacao da amostra
# --------------------------------------------------------------------------- #

BOOLEAN_COLUMNS = ("is_archived", "is_fork", "is_popular_language")

NUMERIC_COLUMNS = (
    "rank",
    "stars",
    "forks",
    "disk_usage_kb",
    "merged_pull_requests",
    "total_pull_requests",
    "releases",
    "total_issues",
    "closed_issues",
    "open_issues",
    "age_days",
    "age_years",
    "days_since_update",
    "days_since_push",
    "closed_issues_ratio",
    "releases_per_year",
    "merged_prs_per_year",
)


def load_dataframe(path: Path | None = None) -> pd.DataFrame:
    """Le o CSV processado ja com os tipos corretos."""
    csv_path = path or config.REPOSITORIES_CSV
    if not csv_path.exists():
        raise SystemExit(
            f"Arquivo nao encontrado: {csv_path}\n"
            "Rode primeiro a coleta:  python -m src.collect_repos --limit 1000"
        )

    frame = pd.read_csv(csv_path, encoding="utf-8-sig")

    for column in NUMERIC_COLUMNS:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")

    for column in BOOLEAN_COLUMNS:
        if column in frame.columns:
            frame[column] = (
                frame[column].astype("string").str.strip().str.lower().eq("true")
            )

    if "language_label" in frame.columns:
        frame["language_label"] = (
            frame["language_label"].astype("string").fillna(metrics.NO_LANGUAGE_LABEL)
        )

    return frame


def describe_numeric(series: pd.Series) -> dict[str, Any]:
    """Resumo de posicao e dispersao resistente a valores extremos."""
    values = pd.to_numeric(series, errors="coerce")
    valid = values.dropna()

    if valid.empty:
        return {
            "n": 0,
            "missing": int(values.isna().sum()),
            "mean": None,
            "std": None,
            "min": None,
            "q1": None,
            "median": None,
            "q3": None,
            "p90": None,
            "max": None,
        }

    return {
        "n": int(valid.size),
        "missing": int(values.isna().sum()),
        "mean": float(valid.mean()),
        "std": float(valid.std(ddof=1)) if valid.size > 1 else 0.0,
        "min": float(valid.min()),
        "q1": float(valid.quantile(0.25)),
        "median": float(valid.median()),
        "q3": float(valid.quantile(0.75)),
        "p90": float(valid.quantile(0.90)),
        "max": float(valid.max()),
    }


def characterize_sample(frame: pd.DataFrame) -> dict[str, Any]:
    """Numeros gerais da amostra, usados na secao de metodologia."""
    collected_at = ""
    if "collected_at" in frame.columns and not frame["collected_at"].isna().all():
        collected_at = str(frame["collected_at"].dropna().iloc[0])

    return {
        "total": int(len(frame)),
        "collected_at": collected_at,
        "stars_min": int(frame["stars"].min()) if "stars" in frame else None,
        "stars_max": int(frame["stars"].max()) if "stars" in frame else None,
        "stars_median": float(frame["stars"].median()) if "stars" in frame else None,
        "archived": int(frame["is_archived"].sum()) if "is_archived" in frame else 0,
        "forks": int(frame["is_fork"].sum()) if "is_fork" in frame else 0,
        "without_language": int(
            (frame["language_label"] == metrics.NO_LANGUAGE_LABEL).sum()
        )
        if "language_label" in frame
        else 0,
        "without_issues": int((frame["total_issues"].fillna(0) == 0).sum())
        if "total_issues" in frame
        else 0,
        "without_releases": int((frame["releases"].fillna(0) == 0).sum())
        if "releases" in frame
        else 0,
    }


# --------------------------------------------------------------------------- #
# Analise por questao de pesquisa
# --------------------------------------------------------------------------- #


def analyze_rq01(frame: pd.DataFrame) -> dict[str, Any]:
    summary = describe_numeric(frame["age_years"])
    bins = [0, 2, 5, 10, 15, float("inf")]
    labels = ["ate 2 anos", "2 a 5 anos", "5 a 10 anos", "10 a 15 anos", "mais de 15 anos"]
    buckets = pd.cut(frame["age_years"], bins=bins, labels=labels, right=False)
    distribution = buckets.value_counts().reindex(labels, fill_value=0)

    summary["distribution"] = {
        label: int(count) for label, count in distribution.items()
    }
    summary["share_above_5y"] = float((frame["age_years"] >= 5).mean())
    summary["oldest"] = _extremes(frame, "age_years", ascending=False)
    summary["newest"] = _extremes(frame, "age_years", ascending=True)
    return summary


def analyze_rq02(frame: pd.DataFrame) -> dict[str, Any]:
    summary = describe_numeric(frame["merged_pull_requests"])
    summary["per_year"] = describe_numeric(frame["merged_prs_per_year"])
    summary["share_above_500"] = float((frame["merged_pull_requests"] >= 500).mean())
    summary["top"] = _extremes(frame, "merged_pull_requests", ascending=False)
    return summary


def analyze_rq03(frame: pd.DataFrame) -> dict[str, Any]:
    summary = describe_numeric(frame["releases"])
    summary["per_year"] = describe_numeric(frame["releases_per_year"])
    summary["share_zero"] = float((frame["releases"].fillna(0) == 0).mean())
    summary["share_above_1_per_year"] = float(
        (frame["releases_per_year"] >= 1).mean()
    )
    summary["top"] = _extremes(frame, "releases", ascending=False)
    return summary


def analyze_rq04(frame: pd.DataFrame) -> dict[str, Any]:
    summary = describe_numeric(frame["days_since_update"])
    summary["push"] = describe_numeric(frame["days_since_push"])
    summary["share_last_7_days"] = float((frame["days_since_update"] <= 7).mean())
    summary["share_last_30_days"] = float((frame["days_since_update"] <= 30).mean())
    summary["share_push_last_30_days"] = float((frame["days_since_push"] <= 30).mean())
    summary["stalest"] = _extremes(frame, "days_since_update", ascending=False)
    return summary


def analyze_rq05(frame: pd.DataFrame) -> dict[str, Any]:
    reference = metrics.load_popular_languages()
    counts = frame["language_label"].value_counts()
    total = int(len(frame))

    rows = []
    for language, count in counts.items():
        is_popular = bool(
            frame.loc[frame["language_label"] == language, "is_popular_language"].any()
        )
        rows.append(
            {
                "language": language,
                "repositories": int(count),
                "share": round(count / total, 6),
                "in_reference_top10": is_popular,
            }
        )

    return {
        "total": total,
        "distinct_languages": int(counts.size),
        "popular_share": float(frame["is_popular_language"].mean()),
        "no_language_share": float(
            (frame["language_label"] == metrics.NO_LANGUAGE_LABEL).mean()
        ),
        "reference": {
            "fonte": reference["fonte"],
            "url": reference["url"],
            "consultado_em": reference["consultado_em"],
            "top_10": reference["top_10"],
        },
        "table": rows,
    }


def analyze_rq06(frame: pd.DataFrame) -> dict[str, Any]:
    summary = describe_numeric(frame["closed_issues_ratio"])
    ratio = frame["closed_issues_ratio"].dropna()
    summary["repositories_without_issues"] = int(
        (frame["total_issues"].fillna(0) == 0).sum()
    )
    summary["share_above_80"] = float((ratio >= 0.80).mean()) if not ratio.empty else None
    summary["share_above_90"] = float((ratio >= 0.90).mean()) if not ratio.empty else None
    summary["total_issues"] = describe_numeric(frame["total_issues"])
    return summary


def analyze_rq07(frame: pd.DataFrame) -> dict[str, Any]:
    """Segmenta as RQ02, RQ03 e RQ04 por linguagem primaria."""
    targets = [
        ("merged_pull_requests", "Pull requests aceitas (RQ02)", "maior"),
        ("releases", "Releases (RQ03)", "maior"),
        ("days_since_update", "Dias desde a ultima atualizacao (RQ04)", "menor"),
    ]

    # --- visao 1: por linguagem individual ------------------------------- #
    with_language = frame[frame["language_label"] != metrics.NO_LANGUAGE_LABEL]
    counts = with_language["language_label"].value_counts()
    eligible = counts[counts >= MIN_REPOS_PER_LANGUAGE]

    by_language = []
    for language in eligible.index:
        subset = with_language[with_language["language_label"] == language]
        row = {
            "language": language,
            "repositories": int(len(subset)),
            "in_reference_top10": bool(subset["is_popular_language"].iloc[0]),
        }
        for column, _, _ in targets:
            row[f"median_{column}"] = float(subset[column].median())
        row["median_releases_per_year"] = float(subset["releases_per_year"].median())
        by_language.append(row)

    by_language.sort(key=lambda item: item["repositories"], reverse=True)

    # --- visao 2: populares x demais ------------------------------------- #
    popular = frame[frame["is_popular_language"]]
    other = frame[~frame["is_popular_language"]]

    comparison: dict[str, Any] = {}
    for column, label, direction in targets:
        median_popular = float(popular[column].median())
        median_other = float(other[column].median())
        favors = (
            median_popular > median_other
            if direction == "maior"
            else median_popular < median_other
        )
        test = mann_whitney_u(popular[column].tolist(), other[column].tolist())
        comparison[column] = {
            "label": label,
            "direction": direction,
            "median_popular": median_popular,
            "median_other": median_other,
            "favors_popular": bool(favors),
            "n_popular": int(popular[column].notna().sum()),
            "n_other": int(other[column].notna().sum()),
            "test": test.describe() if test else "amostra pequena demais para o teste",
            "p_value": test.p_value if test else None,
            "cliffs_delta": test.cliffs_delta if test else None,
            "effect": test.effect_label if test else None,
            "significant": bool(test.significant) if test else None,
        }

    return {
        "by_language": by_language[:TOP_LANGUAGES],
        "by_language_full": by_language,
        "comparison": comparison,
        "min_repos_per_language": MIN_REPOS_PER_LANGUAGE,
    }


def _extremes(frame: pd.DataFrame, column: str, ascending: bool, limit: int = 5):
    subset = frame.dropna(subset=[column]).sort_values(column, ascending=ascending)
    return [
        {
            "repository": row["name_with_owner"],
            "value": float(row[column]),
            "stars": int(row["stars"]) if pd.notna(row["stars"]) else None,
        }
        for _, row in subset.head(limit).iterrows()
    ]


# --------------------------------------------------------------------------- #
# Escrita das tabelas
# --------------------------------------------------------------------------- #


def write_tables(results: dict[str, Any]) -> None:
    config.ensure_directories()

    overview = pd.DataFrame(
        [
            _summary_row("RQ01", "Idade do repositorio (anos)", results["rq01"]),
            _summary_row("RQ02", "Pull requests aceitas", results["rq02"]),
            _summary_row("RQ03", "Total de releases", results["rq03"]),
            _summary_row("RQ04", "Dias desde a ultima atualizacao", results["rq04"]),
            _summary_row("RQ06", "Razao de issues fechadas", results["rq06"]),
        ]
    )
    overview.to_csv(config.TABLES_DIR / "rq_resumo.csv", index=False, encoding="utf-8-sig")

    pd.DataFrame(
        [{"faixa": k, "repositorios": v} for k, v in results["rq01"]["distribution"].items()]
    ).to_csv(config.TABLES_DIR / "rq01_faixas_de_idade.csv", index=False, encoding="utf-8-sig")

    pd.DataFrame(results["rq05"]["table"]).to_csv(
        config.TABLES_DIR / "rq05_linguagens.csv", index=False, encoding="utf-8-sig"
    )

    pd.DataFrame(results["rq07"]["by_language_full"]).to_csv(
        config.TABLES_DIR / "rq07_por_linguagem.csv", index=False, encoding="utf-8-sig"
    )

    pd.DataFrame(
        [
            {
                "metrica": item["label"],
                "mediana_linguagens_populares": item["median_popular"],
                "mediana_demais_linguagens": item["median_other"],
                "favorece_populares": item["favors_popular"],
                "n_populares": item["n_popular"],
                "n_demais": item["n_other"],
                "p_valor": item["p_value"],
                "delta_de_cliff": item["cliffs_delta"],
                "tamanho_do_efeito": item["effect"],
            }
            for item in results["rq07"]["comparison"].values()
        ]
    ).to_csv(
        config.TABLES_DIR / "rq07_populares_vs_demais.csv", index=False, encoding="utf-8-sig"
    )

    # Tabela de apoio para conferencia manual dos valores extremos.
    extremes = []
    for rq, key, label in (
        ("rq01", "oldest", "Mais antigos"),
        ("rq02", "top", "Mais pull requests aceitas"),
        ("rq03", "top", "Mais releases"),
        ("rq04", "stalest", "Mais tempo sem atualizacao"),
    ):
        for item in results[rq][key]:
            extremes.append(
                {
                    "rq": rq.upper(),
                    "categoria": label,
                    "repositorio": item["repository"],
                    "valor": item["value"],
                    "estrelas": item["stars"],
                }
            )
    pd.DataFrame(extremes).to_csv(
        config.TABLES_DIR / "valores_extremos.csv", index=False, encoding="utf-8-sig"
    )


def _summary_row(rq: str, metric: str, summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "rq": rq,
        "metrica": metric,
        "n": summary["n"],
        "ausentes": summary["missing"],
        "minimo": summary["min"],
        "q1": summary["q1"],
        "mediana": summary["median"],
        "q3": summary["q3"],
        "p90": summary["p90"],
        "maximo": summary["max"],
        "media": summary["mean"],
        "desvio_padrao": summary["std"],
    }


# --------------------------------------------------------------------------- #
# Formatacao em portugues
# --------------------------------------------------------------------------- #


def _pt(value: Any, decimals: int = 2) -> str:
    """Formata um numero no padrao brasileiro (milhar '.' e decimal ',')."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "n/d"
    formatted = f"{float(value):,.{decimals}f}"
    return formatted.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _pct(value: Any, decimals: int = 1) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "n/d"
    return f"{_pt(float(value) * 100, decimals)}%"


# --------------------------------------------------------------------------- #
# Relatorio de resultados
# --------------------------------------------------------------------------- #


def render_results_markdown(
    sample: dict[str, Any],
    results: dict[str, Any],
    hypotheses: list[Hypothesis],
    verdicts: dict[str, dict[str, str]],
) -> str:
    lines: list[str] = []
    add = lines.append

    add("# Resultados da analise - Laboratorio 01")
    add("")
    add(
        "> Arquivo gerado por `python -m src.analyze`. Nao editar a mao: "
        "qualquer ajuste deve ser feito no script para que os numeros "
        "continuem reproduziveis."
    )
    add("")
    add(f"- Repositorios analisados: **{_pt(sample['total'], 0)}**")
    add(f"- Data da coleta: **{sample['collected_at'] or 'n/d'}**")
    add(
        f"- Estrelas: de {_pt(sample['stars_min'], 0)} a {_pt(sample['stars_max'], 0)} "
        f"(mediana {_pt(sample['stars_median'], 0)})"
    )
    add(
        f"- Repositorios arquivados: {_pt(sample['archived'], 0)} | "
        f"sem linguagem primaria: {_pt(sample['without_language'], 0)} | "
        f"sem nenhuma issue: {_pt(sample['without_issues'], 0)} | "
        f"sem nenhuma release: {_pt(sample['without_releases'], 0)}"
    )
    add("")

    # ----- painel hipotese x resultado ----------------------------------- #
    add("## Painel hipotese x resultado")
    add("")
    add("| RQ | Hipotese informal | Criterio | Observado | Veredito |")
    add("|---|---|---|---|---|")
    for hypothesis in hypotheses:
        verdict = verdicts[hypothesis.rq]
        add(
            f"| {hypothesis.rq} | {_cell(hypothesis.statement)} | "
            f"{_cell(hypothesis.criterion)} | {_cell(verdict['observado'])} | "
            f"**{verdict['veredito']}** |"
        )
    add("")

    # ----- tabela geral --------------------------------------------------- #
    add("## Valores medianos por questao")
    add("")
    add("| RQ | Metrica | n | Ausentes | Minimo | 1o quartil | **Mediana** | 3o quartil | p90 | Maximo | Media |")
    add("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for rq, label, decimals in (
        ("rq01", "Idade (anos)", 2),
        ("rq02", "Pull requests aceitas", 1),
        ("rq03", "Releases", 1),
        ("rq04", "Dias desde a atualizacao", 2),
        ("rq06", "Razao de issues fechadas", 4),
    ):
        summary = results[rq]
        add(
            f"| {rq.upper()} | {label} | {_pt(summary['n'], 0)} | "
            f"{_pt(summary['missing'], 0)} | {_pt(summary['min'], decimals)} | "
            f"{_pt(summary['q1'], decimals)} | **{_pt(summary['median'], decimals)}** | "
            f"{_pt(summary['q3'], decimals)} | {_pt(summary['p90'], decimals)} | "
            f"{_pt(summary['max'], decimals)} | {_pt(summary['mean'], decimals)} |"
        )
    add("")

    # ----- RQ01 ----------------------------------------------------------- #
    add("## RQ01 - Sistemas populares sao maduros/antigos?")
    add("")
    add(f"Idade mediana: **{_pt(results['rq01']['median'], 2)} anos**. ")
    add(
        f"{_pct(results['rq01']['share_above_5y'])} dos repositorios tem 5 anos ou mais."
    )
    add("")
    add("| Faixa de idade | Repositorios | Participacao |")
    add("|---|---:|---:|")
    for faixa, quantidade in results["rq01"]["distribution"].items():
        add(f"| {faixa} | {_pt(quantidade, 0)} | {_pct(quantidade / sample['total'])} |")
    add("")
    add("![Distribuicao da idade](figures/rq01_idade.png)")
    add("")

    # ----- RQ02 ----------------------------------------------------------- #
    add("## RQ02 - Sistemas populares recebem muita contribuicao externa?")
    add("")
    add(
        f"Mediana de pull requests aceitas: **{_pt(results['rq02']['median'], 1)}** "
        f"(media {_pt(results['rq02']['mean'], 1)}, maximo "
        f"{_pt(results['rq02']['max'], 0)}). A distancia entre media e mediana "
        f"mostra a assimetria da distribuicao: poucos projetos concentram a maior "
        f"parte das contribuicoes."
    )
    add("")
    add(
        f"Normalizando pelo tempo de vida, a mediana e de "
        f"{_pt(results['rq02']['per_year']['median'], 1)} pull requests aceitas por ano. "
        f"{_pct(results['rq02']['share_above_500'])} dos repositorios acumulam 500 ou mais."
    )
    add("")
    add(_extremes_table(results["rq02"]["top"], "Pull requests aceitas"))
    add("")
    add("![Pull requests aceitas](figures/rq02_pull_requests.png)")
    add("")

    # ----- RQ03 ----------------------------------------------------------- #
    add("## RQ03 - Sistemas populares lancam releases com frequencia?")
    add("")
    add(
        f"Mediana de releases: **{_pt(results['rq03']['median'], 1)}**; "
        f"{_pct(results['rq03']['share_zero'])} dos repositorios nao possuem nenhuma "
        f"release publicada e {_pct(results['rq03']['share_above_1_per_year'])} "
        f"mantem ao menos um lancamento por ano de vida "
        f"(mediana de {_pt(results['rq03']['per_year']['median'], 2)} releases por ano)."
    )
    add("")
    add(_extremes_table(results["rq03"]["top"], "Releases"))
    add("")
    add("![Releases](figures/rq03_releases.png)")
    add("")

    # ----- RQ04 ----------------------------------------------------------- #
    add("## RQ04 - Sistemas populares sao atualizados com frequencia?")
    add("")
    add(
        f"Mediana de dias desde a ultima atualizacao: "
        f"**{_pt(results['rq04']['median'], 2)}**. "
        f"{_pct(results['rq04']['share_last_7_days'])} foram atualizados na ultima "
        f"semana e {_pct(results['rq04']['share_last_30_days'])} no ultimo mes."
    )
    add("")
    add(
        f"Verificacao de robustez com `pushedAt` (apenas atividade de codigo): "
        f"mediana de {_pt(results['rq04']['push']['median'], 2)} dias, com "
        f"{_pct(results['rq04']['share_push_last_30_days'])} dos repositorios "
        f"recebendo commits no ultimo mes."
    )
    add("")
    add(_extremes_table(results["rq04"]["stalest"], "Dias sem atualizacao"))
    add("")
    add("![Atualizacao](figures/rq04_atualizacao.png)")
    add("")

    # ----- RQ05 ----------------------------------------------------------- #
    reference = results["rq05"]["reference"]
    add("## RQ05 - Sistemas populares usam as linguagens mais populares?")
    add("")
    add(
        f"Fonte adotada para 'linguagens mais populares': **{reference['fonte']}** "
        f"({reference['url']}), consultada em {reference['consultado_em']}. "
        f"Top 10 de referencia: {', '.join(reference['top_10'])}."
    )
    add("")
    add(
        f"**{_pct(results['rq05']['popular_share'])}** dos repositorios tem como "
        f"linguagem primaria uma das dez da referencia. A amostra cobre "
        f"{_pt(results['rq05']['distinct_languages'], 0)} rotulos distintos, e "
        f"{_pct(results['rq05']['no_language_share'])} dos repositorios nao declaram "
        f"linguagem primaria."
    )
    add("")
    add("| Linguagem | Repositorios | Participacao | No top 10 da referencia |")
    add("|---|---:|---:|:---:|")
    for row in results["rq05"]["table"][:15]:
        marca = "sim" if row["in_reference_top10"] else "nao"
        add(
            f"| {row['language']} | {_pt(row['repositories'], 0)} | "
            f"{_pct(row['share'])} | {marca} |"
        )
    add("")
    add("_Tabela completa em `results/tables/rq05_linguagens.csv`._")
    add("")
    add("![Linguagens](figures/rq05_linguagens.png)")
    add("")

    # ----- RQ06 ----------------------------------------------------------- #
    add("## RQ06 - Sistemas populares fecham a maior parte das issues?")
    add("")
    add(
        f"Razao mediana entre issues fechadas e total de issues: "
        f"**{_pt(results['rq06']['median'], 4)}**. "
        f"{_pct(results['rq06']['share_above_80'])} dos repositorios com issues "
        f"ficam acima de 0,80 e {_pct(results['rq06']['share_above_90'])} acima de 0,90."
    )
    add("")
    add(
        f"{_pt(results['rq06']['repositories_without_issues'], 0)} repositorios nao "
        f"possuem nenhuma issue registrada e foram excluidos deste calculo, pois a "
        f"razao nao esta definida para eles."
    )
    add("")
    add("![Issues fechadas](figures/rq06_issues.png)")
    add("")

    # ----- RQ07 ----------------------------------------------------------- #
    add("## RQ07 - O efeito da linguagem sobre as RQ02, RQ03 e RQ04")
    add("")
    add("### Linguagens populares x demais linguagens")
    add("")
    add(
        "| Metrica | Mediana (linguagens populares) | Mediana (demais) | "
        "Favorece populares? | Teste de Mann-Whitney |"
    )
    add("|---|---:|---:|:---:|---|")
    for item in results["rq07"]["comparison"].values():
        add(
            f"| {item['label']} | {_pt(item['median_popular'], 2)} | "
            f"{_pt(item['median_other'], 2)} | "
            f"{'sim' if item['favors_popular'] else 'nao'} | {item['test']} |"
        )
    add("")
    add(
        f"### Medianas por linguagem "
        f"(linguagens com pelo menos {results['rq07']['min_repos_per_language']} repositorios)"
    )
    add("")
    add(
        "| Linguagem | Repositorios | No top 10 | Mediana de PRs aceitas | "
        "Mediana de releases | Mediana de dias sem atualizacao |"
    )
    add("|---|---:|:---:|---:|---:|---:|")
    for row in results["rq07"]["by_language"]:
        add(
            f"| {row['language']} | {_pt(row['repositories'], 0)} | "
            f"{'sim' if row['in_reference_top10'] else 'nao'} | "
            f"{_pt(row['median_merged_pull_requests'], 1)} | "
            f"{_pt(row['median_releases'], 1)} | "
            f"{_pt(row['median_days_since_update'], 2)} |"
        )
    add("")
    add("_Tabela completa em `results/tables/rq07_por_linguagem.csv`._")
    add("")
    add("![RQ07 por linguagem](figures/rq07_por_linguagem.png)")
    add("")
    add("![RQ07 populares x demais](figures/rq07_populares_vs_demais.png)")
    add("")

    return "\n".join(lines) + "\n"


def _cell(text: str) -> str:
    """Escapa o separador de coluna para nao quebrar a tabela Markdown."""
    return text.replace("|", "/").replace("\n", " ")


def _extremes_table(items: list[dict[str, Any]], value_label: str) -> str:
    lines = [f"| Repositorio | {value_label} | Estrelas |", "|---|---:|---:|"]
    for item in items:
        lines.append(
            f"| {item['repository']} | {_pt(item['value'], 0)} | "
            f"{_pt(item['stars'], 0)} |"
        )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Orquestracao
# --------------------------------------------------------------------------- #


def run(path: Path | None = None) -> dict[str, Any]:
    frame = load_dataframe(path)
    config.ensure_directories()

    sample = characterize_sample(frame)
    results = {
        "rq01": analyze_rq01(frame),
        "rq02": analyze_rq02(frame),
        "rq03": analyze_rq03(frame),
        "rq04": analyze_rq04(frame),
        "rq05": analyze_rq05(frame),
        "rq06": analyze_rq06(frame),
        "rq07": analyze_rq07(frame),
    }

    hypotheses = build_hypotheses()
    verdicts = {h.rq: h.evaluate(results) for h in hypotheses}

    write_tables(results)

    payload = {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "amostra": sample,
        "resultados": results,
        "vereditos": verdicts,
    }
    (config.RESULTS_DIR / "resultados.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )

    markdown = render_results_markdown(sample, results, hypotheses, verdicts)
    (config.RESULTS_DIR / "RESULTADOS.md").write_text(markdown, encoding="utf-8")

    print(f"Tabelas .....: {config.TABLES_DIR}")
    print(f"Resultados ..: {config.RESULTS_DIR / 'RESULTADOS.md'}")
    print(f"Dados brutos : {config.RESULTS_DIR / 'resultados.json'}")
    print()
    for hypothesis in hypotheses:
        verdict = verdicts[hypothesis.rq]
        print(
            f"  {hypothesis.rq}: {verdict['veredito']:<12} "
            f"({verdict['observado']})"
        )

    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analisa os dados coletados.")
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="CSV processado (padrao: data/processed/repositories.csv)",
    )
    args = parser.parse_args(argv)
    run(args.input)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
