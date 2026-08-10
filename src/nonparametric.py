"""Testes nao parametricos implementados sobre numpy.

As metricas deste laboratorio sao fortemente assimetricas e cheias de valores
extremos (poucos repositorios concentram milhares de pull requests). Testes
que assumem normalidade nao se aplicam, e por isso a comparacao entre grupos
da RQ07 usa o teste de Mann-Whitney com o tamanho de efeito delta de Cliff.

As duas funcoes sao escritas aqui em vez de importadas de uma biblioteca
estatistica para manter o projeto com o minimo de dependencias.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass
class MannWhitneyResult:
    """Resultado do teste de Mann-Whitney com aproximacao normal."""

    u_statistic: float
    z_score: float
    p_value: float
    n1: int
    n2: int
    cliffs_delta: float

    @property
    def significant(self) -> bool:
        return self.p_value < 0.05

    @property
    def effect_label(self) -> str:
        """Classificacao usual do delta de Cliff (Romano et al., 2006)."""
        magnitude = abs(self.cliffs_delta)
        if magnitude < 0.147:
            return "desprezivel"
        if magnitude < 0.330:
            return "pequeno"
        if magnitude < 0.474:
            return "medio"
        return "grande"

    def describe(self) -> str:
        veredito = "diferenca significativa" if self.significant else "sem diferenca significativa"
        return (
            f"U={self.u_statistic:.1f}, p={self.p_value:.4g} ({veredito} a 5%), "
            f"delta de Cliff={self.cliffs_delta:+.3f} ({self.effect_label}), "
            f"n1={self.n1}, n2={self.n2}"
        )


def _rankdata(values: np.ndarray) -> np.ndarray:
    """Postos medios, com empates recebendo a media das posicoes ocupadas."""
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(len(values), dtype=float)
    sorted_values = values[order]

    index = 0
    while index < len(values):
        end = index
        while end + 1 < len(values) and sorted_values[end + 1] == sorted_values[index]:
            end += 1
        average_rank = (index + end) / 2.0 + 1.0
        ranks[order[index : end + 1]] = average_rank
        index = end + 1

    return ranks


def _normal_sf(z: float) -> float:
    """Cauda superior da normal padrao via funcao erro complementar."""
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def mann_whitney_u(sample_a, sample_b) -> MannWhitneyResult | None:
    """Compara duas amostras independentes (hipotese alternativa bilateral).

    Devolve ``None`` quando alguma das amostras tem menos de tres observacoes
    validas, caso em que o teste nao teria poder algum.
    """
    a = np.asarray([v for v in sample_a if v is not None and not _is_nan(v)], dtype=float)
    b = np.asarray([v for v in sample_b if v is not None and not _is_nan(v)], dtype=float)

    n1, n2 = len(a), len(b)
    if n1 < 3 or n2 < 3:
        return None

    combined = np.concatenate([a, b])
    ranks = _rankdata(combined)

    rank_sum_a = float(ranks[:n1].sum())
    u1 = rank_sum_a - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    u_statistic = min(u1, u2)

    mean_u = n1 * n2 / 2.0

    # Correcao de empates na variancia.
    _, counts = np.unique(combined, return_counts=True)
    tie_term = float(np.sum(counts**3 - counts))
    n = n1 + n2
    variance = (n1 * n2 / 12.0) * ((n + 1) - tie_term / (n * (n - 1)))

    if variance <= 0:
        return MannWhitneyResult(u_statistic, 0.0, 1.0, n1, n2, 0.0)

    # Correcao de continuidade de 0,5.
    z = (abs(u1 - mean_u) - 0.5) / math.sqrt(variance)
    p_value = min(1.0, 2.0 * _normal_sf(z))

    return MannWhitneyResult(
        u_statistic=u_statistic,
        z_score=z,
        p_value=p_value,
        n1=n1,
        n2=n2,
        cliffs_delta=(2.0 * u1) / (n1 * n2) - 1.0,
    )


def _is_nan(value) -> bool:
    try:
        return math.isnan(float(value))
    except (TypeError, ValueError):
        return True
