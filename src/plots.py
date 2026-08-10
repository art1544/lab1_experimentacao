"""Geracao dos graficos de apoio ao relatorio (Lab01S03).

Cada questao de pesquisa gera uma figura em ``results/figures/``. As metricas
de contagem (pull requests, releases, dias sem atualizacao) sao mostradas em
escala logaritmica porque suas distribuicoes se estendem por varias ordens de
grandeza; em escala linear as barras se acumulam todas na primeira faixa e o
grafico nao informa nada.

Uso:
    python -m src.plots
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # backend sem interface grafica, para rodar em qualquer maquina

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import config, metrics
from .analyze import MIN_REPOS_PER_LANGUAGE, TOP_LANGUAGES, load_dataframe

# Paleta unica do relatorio, para que as figuras conversem entre si.
COLOR_MAIN = "#2f5d8a"
COLOR_ACCENT = "#c1502e"
COLOR_NEUTRAL = "#9aa5b1"
COLOR_MEDIAN = "#1b1b1b"

FIGSIZE_WIDE = (11, 4.6)
FIGSIZE_TALL = (11, 8.5)
DPI = 150


def _setup_style() -> None:
    plt.rcParams.update(
        {
            "figure.dpi": DPI,
            "savefig.dpi": DPI,
            "savefig.bbox": "tight",
            "font.size": 10,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.grid": True,
            "axes.axisbelow": True,
            "grid.alpha": 0.25,
            "grid.linestyle": "--",
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )


def _save(fig: plt.Figure, name: str) -> Path:
    config.FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    path = config.FIGURES_DIR / name
    fig.savefig(path)
    plt.close(fig)
    print(f"  {path.name}")
    return path


def _mark_median(ax: plt.Axes, value: float, label: str, unit: str = "") -> None:
    ax.axvline(value, color=COLOR_MEDIAN, linestyle="--", linewidth=1.4)
    ax.annotate(
        f"{label}: {value:,.2f}{unit}".replace(",", "."),
        xy=(value, ax.get_ylim()[1] * 0.92),
        xytext=(6, 0),
        textcoords="offset points",
        fontsize=9,
        color=COLOR_MEDIAN,
        fontweight="bold",
    )


def _ecdf(ax: plt.Axes, values: pd.Series, xlabel: str, log: bool = False) -> None:
    """Distribuicao acumulada empirica: le-se 'que fracao esta abaixo de x'."""
    data = np.sort(values.dropna().to_numpy(dtype=float))
    if data.size == 0:
        return
    y = np.arange(1, data.size + 1) / data.size
    ax.step(data, y, where="post", color=COLOR_MAIN, linewidth=1.8)
    ax.axhline(0.5, color=COLOR_ACCENT, linestyle=":", linewidth=1.2)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Fracao acumulada dos repositorios")
    ax.set_title("Distribuicao acumulada")
    if log:
        ax.set_xscale("symlog")


def _fit_scale(ax: plt.Axes, values: list[float], threshold: float = 50.0) -> None:
    """Escolhe entre eixo linear e logaritmico conforme a amplitude dos dados.

    Escala logaritmica so ajuda quando os valores se espalham por ordens de
    grandeza. Aplicada a valores parecidos, ela achata todas as barras contra o
    topo; aplicada a valores nulos, simplesmente some com a barra. Nos dois
    casos o eixo linear informa mais.
    """
    finitos = [v for v in values if v is not None and np.isfinite(v)]
    if not finitos:
        ax.set_ylim(0, 1)
        return

    maximo = max(finitos)
    minimo = min(finitos)
    amplitude_grande = minimo > 0 and maximo / minimo > threshold

    if amplitude_grande:
        ax.set_yscale("log")
        ax.set_ylim(minimo / 2, maximo * 4)
    else:
        ax.set_ylim(0, maximo * 1.28 if maximo > 0 else 1)


def _log_bins(values: pd.Series, bins: int = 40) -> np.ndarray:
    """Faixas espacadas em escala logaritmica, tolerando zeros."""
    data = values.dropna().to_numpy(dtype=float)
    data = data[data >= 0]
    top = max(float(data.max()), 1.0) if data.size else 1.0
    return np.logspace(0, np.log10(top + 1), bins)


# --------------------------------------------------------------------------- #
# Uma figura por questao de pesquisa
# --------------------------------------------------------------------------- #


def plot_rq01(frame: pd.DataFrame) -> None:
    ages = frame["age_years"].dropna()
    fig, (left, right) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    left.hist(ages, bins=30, color=COLOR_MAIN, edgecolor="white", linewidth=0.6)
    left.set_title("RQ01 - Idade dos repositorios")
    left.set_xlabel("Idade (anos)")
    left.set_ylabel("Repositorios")
    _mark_median(left, float(ages.median()), "mediana", " anos")

    right.boxplot(
        ages,
        orientation="horizontal",
        widths=0.5,
        patch_artist=True,
        boxprops={"facecolor": COLOR_MAIN, "alpha": 0.55},
        medianprops={"color": COLOR_ACCENT, "linewidth": 2},
        flierprops={"marker": ".", "markersize": 4, "alpha": 0.4},
        tick_labels=["idade"],
    )
    right.set_title("Dispersao da idade")
    right.set_xlabel("Idade (anos)")

    fig.suptitle("Sistemas populares sao maduros/antigos?", fontsize=12, y=1.02)
    _save(fig, "rq01_idade.png")


def plot_rq02(frame: pd.DataFrame) -> None:
    values = frame["merged_pull_requests"].dropna()
    fig, (left, right) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    left.hist(
        values.clip(lower=1),
        bins=_log_bins(values),
        color=COLOR_MAIN,
        edgecolor="white",
        linewidth=0.5,
    )
    left.set_xscale("log")
    left.set_title("RQ02 - Pull requests aceitas")
    left.set_xlabel("Pull requests aceitas (escala logaritmica)")
    left.set_ylabel("Repositorios")
    _mark_median(left, float(values.median()), "mediana")

    _ecdf(right, values, "Pull requests aceitas (escala logaritmica)", log=True)

    fig.suptitle(
        "Sistemas populares recebem muita contribuicao externa?", fontsize=12, y=1.02
    )
    _save(fig, "rq02_pull_requests.png")


def plot_rq03(frame: pd.DataFrame) -> None:
    values = frame["releases"].fillna(0)
    fig, (left, right) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    left.hist(
        values.clip(lower=1),
        bins=_log_bins(values),
        color=COLOR_MAIN,
        edgecolor="white",
        linewidth=0.5,
    )
    left.set_xscale("log")
    left.set_title("RQ03 - Total de releases")
    left.set_xlabel("Releases (escala logaritmica)")
    left.set_ylabel("Repositorios")
    _mark_median(left, float(values.median()), "mediana")

    faixas = ["0", "1 a 9", "10 a 49", "50 a 199", "200 ou mais"]
    contagens = [
        int((values == 0).sum()),
        int(values.between(1, 9).sum()),
        int(values.between(10, 49).sum()),
        int(values.between(50, 199).sum()),
        int((values >= 200).sum()),
    ]
    cores = [COLOR_ACCENT] + [COLOR_MAIN] * 4
    barras = right.bar(faixas, contagens, color=cores, edgecolor="white")
    right.bar_label(barras, padding=2, fontsize=9)
    right.set_title("Repositorios por faixa de releases")
    right.set_ylabel("Repositorios")
    right.set_ylim(0, max(contagens) * 1.18 if contagens else 1)

    fig.suptitle("Sistemas populares lancam releases com frequencia?", fontsize=12, y=1.02)
    _save(fig, "rq03_releases.png")


def plot_rq04(frame: pd.DataFrame) -> None:
    values = frame["days_since_update"].dropna()
    fig, (left, right) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    left.hist(
        values.clip(lower=0.01),
        bins=_log_bins(values),
        color=COLOR_MAIN,
        edgecolor="white",
        linewidth=0.5,
    )
    left.set_xscale("log")
    left.set_title("RQ04 - Dias desde a ultima atualizacao")
    left.set_xlabel("Dias (escala logaritmica)")
    left.set_ylabel("Repositorios")
    _mark_median(left, float(values.median()), "mediana", " dias")

    faixas = ["ate 1 dia", "ate 7 dias", "ate 30 dias", "ate 180 dias", "mais de 180"]
    contagens = [
        int((values <= 1).sum()),
        int(values.between(1, 7, inclusive="right").sum()),
        int(values.between(7, 30, inclusive="right").sum()),
        int(values.between(30, 180, inclusive="right").sum()),
        int((values > 180).sum()),
    ]
    barras = right.bar(faixas, contagens, color=COLOR_MAIN, edgecolor="white")
    right.bar_label(barras, padding=2, fontsize=9)
    right.set_title("Repositorios por janela de atualizacao")
    right.set_ylabel("Repositorios")
    right.tick_params(axis="x", labelrotation=15)
    right.set_ylim(0, max(contagens) * 1.18 if contagens else 1)

    fig.suptitle("Sistemas populares sao atualizados com frequencia?", fontsize=12, y=1.02)
    _save(fig, "rq04_atualizacao.png")


def plot_rq05(frame: pd.DataFrame) -> None:
    counts = frame["language_label"].value_counts().head(15)
    populares = {
        language: bool(
            frame.loc[frame["language_label"] == language, "is_popular_language"].any()
        )
        for language in counts.index
    }

    fig, ax = plt.subplots(figsize=(11, 6))
    posicoes = np.arange(len(counts))[::-1]
    cores = [COLOR_MAIN if populares[lang] else COLOR_NEUTRAL for lang in counts.index]

    barras = ax.barh(posicoes, counts.to_numpy(), color=cores, edgecolor="white")
    ax.set_yticks(posicoes, list(counts.index))
    ax.bar_label(barras, padding=3, fontsize=9)
    ax.set_xlabel("Repositorios")
    ax.set_title("RQ05 - Linguagem primaria dos 15 rotulos mais frequentes")
    ax.set_xlim(0, counts.max() * 1.14)

    ax.legend(
        handles=[
            plt.Rectangle((0, 0), 1, 1, color=COLOR_MAIN),
            plt.Rectangle((0, 0), 1, 1, color=COLOR_NEUTRAL),
        ],
        labels=["No top 10 da referencia", "Fora do top 10 da referencia"],
        loc="lower right",
        frameon=True,
    )

    fig.suptitle(
        "Sistemas populares sao escritos nas linguagens mais populares?",
        fontsize=12,
        y=0.97,
    )
    _save(fig, "rq05_linguagens.png")


def plot_rq06(frame: pd.DataFrame) -> None:
    values = frame["closed_issues_ratio"].dropna()
    fig, (left, right) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    left.hist(
        values, bins=np.linspace(0, 1, 41), color=COLOR_MAIN, edgecolor="white", linewidth=0.5
    )
    left.set_title("RQ06 - Razao de issues fechadas")
    left.set_xlabel("Issues fechadas / total de issues")
    left.set_ylabel("Repositorios")
    left.set_xlim(0, 1)
    _mark_median(left, float(values.median()), "mediana")

    _ecdf(right, values, "Issues fechadas / total de issues")
    right.set_xlim(0, 1)

    fig.suptitle(
        "Sistemas populares possuem alto percentual de issues fechadas?",
        fontsize=12,
        y=1.02,
    )
    _save(fig, "rq06_issues.png")


def plot_rq07_by_language(frame: pd.DataFrame) -> None:
    com_linguagem = frame[frame["language_label"] != metrics.NO_LANGUAGE_LABEL]
    contagens = com_linguagem["language_label"].value_counts()
    elegiveis = contagens[contagens >= MIN_REPOS_PER_LANGUAGE].head(TOP_LANGUAGES)

    if elegiveis.empty:
        return

    linguagens = list(elegiveis.index)
    populares = [
        bool(
            com_linguagem.loc[
                com_linguagem["language_label"] == lang, "is_popular_language"
            ].iloc[0]
        )
        for lang in linguagens
    ]
    cores = [COLOR_MAIN if p else COLOR_NEUTRAL for p in populares]

    paineis = [
        ("merged_pull_requests", "Mediana de pull requests aceitas (RQ02)"),
        ("releases", "Mediana de releases (RQ03)"),
        ("days_since_update", "Mediana de dias sem atualizacao (RQ04)"),
    ]

    fig, eixos = plt.subplots(3, 1, figsize=FIGSIZE_TALL, sharex=True)
    for ax, (coluna, titulo) in zip(eixos, paineis):
        medianas = [
            float(com_linguagem.loc[com_linguagem["language_label"] == lang, coluna].median())
            for lang in linguagens
        ]
        barras = ax.bar(linguagens, medianas, color=cores, edgecolor="white")
        ax.bar_label(barras, fmt="%.1f", padding=2, fontsize=8)
        ax.set_title(titulo)
        _fit_scale(ax, medianas)

    eixos[-1].tick_params(axis="x", labelrotation=20)
    fig.suptitle(
        "RQ07 - RQ02, RQ03 e RQ04 por linguagem primaria\n"
        f"(linguagens com pelo menos {MIN_REPOS_PER_LANGUAGE} repositorios; "
        "azul = top 10 da referencia)",
        fontsize=12,
    )
    fig.tight_layout()
    _save(fig, "rq07_por_linguagem.png")


def plot_rq07_groups(frame: pd.DataFrame) -> None:
    populares = frame[frame["is_popular_language"]]
    demais = frame[~frame["is_popular_language"]]

    paineis = [
        ("merged_pull_requests", "Pull requests aceitas (RQ02)"),
        ("releases", "Releases (RQ03)"),
        ("days_since_update", "Dias sem atualizacao (RQ04)"),
    ]

    fig, eixos = plt.subplots(1, 3, figsize=(12, 4.6))
    for ax, (coluna, titulo) in zip(eixos, paineis):
        dados = [
            populares[coluna].dropna().to_numpy(dtype=float),
            demais[coluna].dropna().to_numpy(dtype=float),
        ]
        caixa = ax.boxplot(
            dados,
            patch_artist=True,
            widths=0.55,
            medianprops={"color": COLOR_MEDIAN, "linewidth": 2},
            flierprops={"marker": ".", "markersize": 3, "alpha": 0.3},
            tick_labels=["Top 10", "Demais"],
        )
        for corpo, cor in zip(caixa["boxes"], (COLOR_MAIN, COLOR_NEUTRAL)):
            corpo.set_facecolor(cor)
            corpo.set_alpha(0.65)
        ax.set_yscale("symlog")
        ax.set_title(titulo)
        ax.set_ylabel("valor (escala logaritmica)")

    fig.suptitle(
        "RQ07 - Linguagens do top 10 da referencia x demais linguagens",
        fontsize=12,
        y=1.03,
    )
    fig.tight_layout()
    _save(fig, "rq07_populares_vs_demais.png")


def plot_sample_overview(frame: pd.DataFrame) -> None:
    """Figura de caracterizacao da amostra, usada na metodologia."""
    fig, (left, right) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    estrelas = frame["stars"].dropna()
    left.plot(frame["rank"], estrelas, color=COLOR_MAIN, linewidth=1.6)
    left.set_yscale("log")
    left.set_title("Estrelas por posicao no ranking")
    left.set_xlabel("Posicao (1 = mais estrelado)")
    left.set_ylabel("Estrelas (escala logaritmica)")

    criacao = pd.to_datetime(frame["created_at"], errors="coerce", utc=True)
    por_ano = criacao.dt.year.value_counts().sort_index()
    barras = right.bar(por_ano.index.astype(int), por_ano.to_numpy(), color=COLOR_MAIN)
    right.bar_label(barras, padding=2, fontsize=7)
    right.set_title("Repositorios da amostra por ano de criacao")
    right.set_xlabel("Ano de criacao")
    right.set_ylabel("Repositorios")

    fig.suptitle("Caracterizacao da amostra", fontsize=12, y=1.02)
    _save(fig, "amostra_visao_geral.png")


# --------------------------------------------------------------------------- #
# Orquestracao
# --------------------------------------------------------------------------- #


def run(path: Path | None = None) -> None:
    _setup_style()
    frame = load_dataframe(path)
    config.ensure_directories()

    print("Gerando figuras:")
    plot_sample_overview(frame)
    plot_rq01(frame)
    plot_rq02(frame)
    plot_rq03(frame)
    plot_rq04(frame)
    plot_rq05(frame)
    plot_rq06(frame)
    plot_rq07_by_language(frame)
    plot_rq07_groups(frame)
    print(f"\nFiguras salvas em {config.FIGURES_DIR}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera os graficos do relatorio.")
    parser.add_argument("--input", type=Path, default=None, help="CSV processado")
    args = parser.parse_args(argv)
    run(args.input)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
