"""Normalizacao dos dados brutos e calculo das metricas de cada RQ.

Este modulo e a fronteira entre a coleta (que so sabe falar GraphQL) e a
analise (que so sabe falar tabela). Ele achata a resposta aninhada da API em
um registro plano e deriva as metricas exigidas pelas sete questoes de
pesquisa.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import config

# --------------------------------------------------------------------------- #
# Esquema da tabela
# --------------------------------------------------------------------------- #

#: Campos vindos diretamente da API, na ordem em que aparecem no CSV bruto.
RAW_FIELDS: tuple[str, ...] = (
    "rank",
    "name_with_owner",
    "owner",
    "name",
    "url",
    "created_at",
    "updated_at",
    "pushed_at",
    "last_commit_at",
    "default_branch",
    "primary_language",
    "license",
    "stars",
    "forks",
    "disk_usage_kb",
    "is_archived",
    "is_fork",
    "merged_pull_requests",
    "total_pull_requests",
    "releases",
    "total_issues",
    "closed_issues",
    "open_issues",
    "description",
    "collected_at",
)

#: Metricas derivadas, acrescentadas ao CSV processado.
DERIVED_FIELDS: tuple[str, ...] = (
    "age_days",
    "age_years",
    "days_since_update",
    "days_since_push",
    "closed_issues_ratio",
    "releases_per_year",
    "merged_prs_per_year",
    "language_label",
    "is_popular_language",
)

PROCESSED_FIELDS: tuple[str, ...] = RAW_FIELDS + DERIVED_FIELDS

#: Rotulo unico para repositorios sem linguagem primaria declarada (o GitHub
#: devolve null, por exemplo, em repositorios so com Markdown ou so com dados).
NO_LANGUAGE_LABEL = "Nao informada"


# --------------------------------------------------------------------------- #
# Fonte de "linguagens mais populares" (RQ05 / RQ07)
# --------------------------------------------------------------------------- #

REFERENCE_FILE = config.DATA_DIR / "reference" / "linguagens_populares.json"


def load_popular_languages(path: Path | None = None) -> dict[str, Any]:
    """Le a lista de linguagens mais populares e sua fonte bibliografica."""
    reference_path = path or REFERENCE_FILE
    with reference_path.open(encoding="utf-8") as handle:
        reference = json.load(handle)

    reference["_normalizado"] = {
        _normalize_language(name) for name in reference["top_10"]
    }
    return reference


def _normalize_language(name: str | None) -> str:
    """Normaliza o nome da linguagem para comparacao entre fontes distintas."""
    if not name:
        return ""
    return name.strip().casefold()


# --------------------------------------------------------------------------- #
# Achatamento do no devolvido pela API
# --------------------------------------------------------------------------- #


def flatten_repository(node: dict[str, Any], rank: int, collected_at: str) -> dict[str, Any]:
    """Converte um no ``Repository`` do GraphQL em um registro plano."""
    language = (node.get("primaryLanguage") or {}).get("name")
    license_info = (node.get("licenseInfo") or {}).get("spdxId")
    branch = node.get("defaultBranchRef") or {}
    target = branch.get("target") or {}

    return {
        "rank": rank,
        "name_with_owner": node.get("nameWithOwner"),
        "owner": (node.get("owner") or {}).get("login"),
        "name": node.get("name"),
        "url": node.get("url"),
        "created_at": node.get("createdAt"),
        "updated_at": node.get("updatedAt"),
        "pushed_at": node.get("pushedAt"),
        "last_commit_at": target.get("committedDate"),
        "default_branch": branch.get("name"),
        "primary_language": language,
        "license": license_info,
        "stars": node.get("stargazerCount"),
        "forks": node.get("forkCount"),
        "disk_usage_kb": node.get("diskUsage"),
        "is_archived": node.get("isArchived"),
        "is_fork": node.get("isFork"),
        "merged_pull_requests": _total(node.get("mergedPullRequests")),
        "total_pull_requests": _total(node.get("allPullRequests")),
        "releases": _total(node.get("releases")),
        "total_issues": _total(node.get("allIssues")),
        "closed_issues": _total(node.get("closedIssues")),
        "open_issues": _total(node.get("openIssues")),
        "description": _sanitize_text(node.get("description")),
        "collected_at": collected_at,
    }


def _total(connection: dict[str, Any] | None) -> int | None:
    if not connection:
        return None
    value = connection.get("totalCount")
    return int(value) if value is not None else None


def _sanitize_text(text: str | None) -> str:
    """Remove quebras de linha para manter o CSV com uma linha por registro."""
    if not text:
        return ""
    return " ".join(text.split())


# --------------------------------------------------------------------------- #
# Metricas derivadas
# --------------------------------------------------------------------------- #


def parse_iso(value: str | None) -> datetime | None:
    """Interpreta um instante ISO-8601 no formato devolvido pelo GitHub."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def enrich(record: dict[str, Any], reference: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Acrescenta ao registro as metricas derivadas de cada questao de pesquisa."""
    enriched = dict(record)

    created = parse_iso(record.get("created_at"))
    updated = parse_iso(record.get("updated_at"))
    pushed = parse_iso(record.get("pushed_at"))

    # RQ01 - idade do repositorio.
    age_days = _days_between(created, now)
    enriched["age_days"] = age_days
    enriched["age_years"] = round(age_days / 365.25, 4) if age_days is not None else None

    # RQ04 - tempo desde a ultima atualizacao. 'updated_at' e a metrica
    # principal (leitura literal do enunciado); 'pushed_at' entra como
    # verificacao de robustez, por refletir apenas atividade de codigo.
    enriched["days_since_update"] = _days_between(updated, now)
    enriched["days_since_push"] = _days_between(pushed, now)

    # RQ06 - razao entre issues fechadas e total de issues. Repositorios sem
    # nenhuma issue ficam com valor ausente em vez de zero: a razao nao esta
    # definida e imputar 0 empurraria a mediana artificialmente para baixo.
    total_issues = record.get("total_issues")
    closed_issues = record.get("closed_issues")
    if total_issues and closed_issues is not None:
        enriched["closed_issues_ratio"] = round(closed_issues / total_issues, 6)
    else:
        enriched["closed_issues_ratio"] = None

    # Normalizacoes por ano de vida, usadas na discussao das RQ02 e RQ03 para
    # separar "muito" de "ha muito tempo".
    years = enriched["age_years"]
    enriched["releases_per_year"] = _per_year(record.get("releases"), years)
    enriched["merged_prs_per_year"] = _per_year(record.get("merged_pull_requests"), years)

    # RQ05 e RQ07 - linguagem primaria.
    language = record.get("primary_language")
    enriched["language_label"] = language or NO_LANGUAGE_LABEL
    enriched["is_popular_language"] = (
        _normalize_language(language) in reference["_normalizado"] if language else False
    )

    return enriched


def _days_between(start: datetime | None, end: datetime) -> float | None:
    if start is None:
        return None
    return round((end - start).total_seconds() / 86400.0, 4)


def _per_year(total: int | None, years: float | None) -> float | None:
    if total is None or not years or years <= 0:
        return None
    return round(total / years, 4)


def enrich_all(
    records: Iterable[dict[str, Any]],
    reference: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Aplica :func:`enrich` a uma colecao inteira de registros."""
    reference = reference or load_popular_languages()
    now = now or datetime.now(timezone.utc)
    return [enrich(record, reference, now) for record in records]
