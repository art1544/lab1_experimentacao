"""Snapshot do GitHub Projects (v2) do grupo - Parte 2, item 6.

O GitHub Projects nao expoe, pela API, o historico de movimentacao dos cartoes
entre colunas. A serie de snapshots gerada por este script cumpre esse papel:
a cada fechamento de sprint um arquivo CSV registra a fotografia do quadro, e
o acumulado dessas fotografias vira a base de dados dos Laboratorios 04 e 05.

Alem do CSV da sprint, o script:

* mantem um historico consolidado (``historico_snapshots.csv``) com todas as
  fotografias ja tiradas, pronto para analise longitudinal;
* emite um diagnostico de qualidade do quadro, verificando os pontos que o
  enunciado penaliza: cartoes que sao rascunho em vez de Issue, Issues sem
  responsavel e o limite de trabalho em andamento da coluna Doing.

Uso:
    python -m src.project_snapshot --owner meu-usuario --number 3 --sprint Lab01S02
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from . import config, queries
from .github_client import GitHubAPIError, GitHubGraphQLClient, build_client

SNAPSHOTS_DIR = config.DATA_DIR / "snapshots"
HISTORY_FILE = SNAPSHOTS_DIR / "historico_snapshots.csv"

#: Nome do campo de coluna do quadro. E o padrao do GitHub Projects; so precisa
#: ser alterado se o grupo renomear o campo.
STATUS_FIELD = "Status"

#: Nome da coluna sujeita a limite de trabalho em andamento.
WIP_COLUMN = "Doing"

#: Limite de trabalho em andamento adotado pelo grupo (ver docs/PROCESSO_KANBAN.md).
WIP_LIMIT = 3

PAGE_SIZE = 50

BASE_COLUMNS = (
    "snapshot_date",
    "snapshot_at",
    "sprint",
    "project_number",
    "project_title",
    "item_id",
    "item_type",
    "content_type",
    "issue_number",
    "title",
    "url",
    "state",
    "status",
    "assignees",
    "labels",
    "milestone",
    "content_created_at",
    "content_closed_at",
    "item_created_at",
    "item_updated_at",
)


# --------------------------------------------------------------------------- #
# Descoberta do tipo de dono
# --------------------------------------------------------------------------- #


def detect_owner_type(client: GitHubGraphQLClient, owner: str) -> str:
    """Descobre se o login pertence a um usuario ou a uma organizacao."""
    data = client.execute(queries.OWNER_TYPE_PROBE, {"login": owner})
    node = data.get("repositoryOwner")
    if not node:
        raise GitHubAPIError(f"login '{owner}' nao encontrado no GitHub")
    return "organization" if node["__typename"] == "Organization" else "user"


# --------------------------------------------------------------------------- #
# Coleta dos itens
# --------------------------------------------------------------------------- #


def fetch_items(
    client: GitHubGraphQLClient, owner: str, number: int, owner_type: str
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Percorre todas as paginas de itens do Project."""
    query = queries.project_items_query(owner_type)
    cursor: str | None = None
    nodes: list[dict[str, Any]] = []
    project_meta: dict[str, Any] = {}

    while True:
        data = client.execute(
            query,
            {"owner": owner, "number": number, "pageSize": PAGE_SIZE, "cursor": cursor},
        )
        owner_node = data.get(owner_type)
        if not owner_node:
            raise GitHubAPIError(f"login '{owner}' nao encontrado como {owner_type}")

        project = owner_node.get("projectV2")
        if not project:
            raise GitHubAPIError(
                f"Project numero {number} nao encontrado para '{owner}'.\n"
                "Confira o numero na URL do quadro "
                "(https://github.com/users/<login>/projects/<numero>) e garanta que o "
                "token tenha os escopos 'project' e 'read:project'."
            )

        project_meta = {
            "number": project.get("number"),
            "title": project.get("title"),
            "url": project.get("url"),
        }

        items = project.get("items") or {}
        nodes.extend(node for node in (items.get("nodes") or []) if node)

        page_info = items.get("pageInfo") or {}
        print(
            f"  {len(nodes)}/{items.get('totalCount', '?')} itens lidos "
            f"({client.last_rate_limit.describe()})",
            flush=True,
        )
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")

    return project_meta, nodes


# --------------------------------------------------------------------------- #
# Achatamento
# --------------------------------------------------------------------------- #


def _field_values(item: dict[str, Any]) -> dict[str, Any]:
    """Converte a lista de valores de campo em um dicionario nome -> valor."""
    values: dict[str, Any] = {}
    for node in (item.get("fieldValues") or {}).get("nodes") or []:
        if not node:
            continue
        name = (node.get("field") or {}).get("name")
        if not name:
            continue
        for key in (
            "singleSelectValue",
            "textValue",
            "numberValue",
            "dateValue",
            "iterationValue",
        ):
            if key in node and node[key] is not None:
                values[name] = node[key]
                break
    return values


def flatten_item(
    item: dict[str, Any],
    project_meta: dict[str, Any],
    sprint: str,
    snapshot_at: datetime,
) -> dict[str, Any]:
    content = item.get("content") or {}
    fields = _field_values(item)

    assignees = [
        node["login"]
        for node in ((content.get("assignees") or {}).get("nodes") or [])
        if node
    ]
    labels = [
        node["name"] for node in ((content.get("labels") or {}).get("nodes") or []) if node
    ]

    row: dict[str, Any] = {
        "snapshot_date": snapshot_at.date().isoformat(),
        "snapshot_at": snapshot_at.isoformat(),
        "sprint": sprint,
        "project_number": project_meta.get("number"),
        "project_title": project_meta.get("title"),
        "item_id": item.get("id"),
        "item_type": item.get("type"),
        "content_type": content.get("__typename", ""),
        "issue_number": content.get("number"),
        "title": _one_line(content.get("title")),
        "url": content.get("url"),
        # Issue e PullRequest devolvem o estado em apelidos diferentes porque
        # os dois campos tem tipos de enumeracao distintos (ver src/queries.py).
        "state": content.get("issueState") or content.get("pullRequestState") or "",
        "status": fields.get(STATUS_FIELD, ""),
        "assignees": ";".join(assignees),
        "labels": ";".join(labels),
        "milestone": (content.get("milestone") or {}).get("title", ""),
        "content_created_at": content.get("createdAt"),
        "content_closed_at": content.get("closedAt"),
        "item_created_at": item.get("createdAt"),
        "item_updated_at": item.get("updatedAt"),
    }

    # Campos personalizados do quadro (Sprint, Estimativa, Iteracao...) entram
    # como colunas extras prefixadas, sem colidir com as colunas fixas.
    for name, value in fields.items():
        if name != STATUS_FIELD:
            row[f"campo_{name}"] = value

    return row


def _one_line(text: str | None) -> str:
    return " ".join(text.split()) if text else ""


# --------------------------------------------------------------------------- #
# Diagnostico de qualidade do quadro
# --------------------------------------------------------------------------- #


def diagnose(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Verifica os pontos que o enunciado penaliza na avaliacao do quadro."""
    por_status: dict[str, int] = {}
    for row in rows:
        chave = row.get("status") or "(sem Status)"
        por_status[chave] = por_status.get(chave, 0) + 1

    rascunhos = [row["title"] for row in rows if row.get("item_type") == "DRAFT_ISSUE"]
    sem_responsavel = [
        f"#{row['issue_number']} {row['title']}"
        for row in rows
        if row.get("item_type") != "DRAFT_ISSUE" and not row.get("assignees")
    ]
    em_andamento = por_status.get(WIP_COLUMN, 0)

    alertas: list[str] = []
    if rascunhos:
        alertas.append(
            f"{len(rascunhos)} cartao(oes) sao rascunho (draft issue). O enunciado "
            f"exige que todo cartao seja uma Issue de verdade, rastreavel pela API."
        )
    if sem_responsavel:
        alertas.append(
            f"{len(sem_responsavel)} Issue(s) sem responsavel no campo Assignee."
        )
    if em_andamento > WIP_LIMIT:
        alertas.append(
            f"Limite de trabalho em andamento estourado: {em_andamento} cartoes em "
            f"'{WIP_COLUMN}' contra o limite de {WIP_LIMIT}."
        )

    return {
        "total_itens": len(rows),
        "por_status": por_status,
        "rascunhos": rascunhos,
        "sem_responsavel": sem_responsavel,
        "wip_atual": em_andamento,
        "wip_limite": WIP_LIMIT,
        "alertas": alertas,
    }


def print_diagnosis(diagnosis: dict[str, Any]) -> None:
    print("\nDistribuicao por coluna:")
    for status, quantidade in sorted(
        diagnosis["por_status"].items(), key=lambda item: -item[1]
    ):
        marca = ""
        if status == WIP_COLUMN:
            marca = f"   (limite: {diagnosis['wip_limite']})"
        print(f"  {status:<20} {quantidade:>3}{marca}")

    if diagnosis["alertas"]:
        print("\nPontos de atencao:")
        for alerta in diagnosis["alertas"]:
            print(f"  ! {alerta}")
    else:
        print("\nQuadro em conformidade com as regras do laboratorio.")


# --------------------------------------------------------------------------- #
# Gravacao
# --------------------------------------------------------------------------- #


def write_snapshot(rows: list[dict[str, Any]], sprint: str, snapshot_day: date) -> Path:
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)

    fieldnames = list(BASE_COLUMNS)
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)

    slug = sprint.lower().replace(" ", "-") if sprint else "snapshot"
    path = SNAPSHOTS_DIR / f"{snapshot_day.isoformat()}_{slug}.csv"

    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    _append_history(rows, fieldnames)
    return path


def _append_history(rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    """Acumula todas as fotografias em um unico arquivo longitudinal."""
    existing: list[dict[str, Any]] = []
    if HISTORY_FILE.exists():
        with HISTORY_FILE.open(encoding="utf-8-sig", newline="") as handle:
            existing = list(csv.DictReader(handle))

    combined_fields = list(fieldnames)
    for row in existing:
        for key in row:
            if key not in combined_fields:
                combined_fields.append(key)

    with HISTORY_FILE.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=combined_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(existing)
        writer.writerows(rows)


# --------------------------------------------------------------------------- #
# Linha de comando
# --------------------------------------------------------------------------- #


def run(owner: str, number: int, sprint: str, owner_type: str | None = None) -> Path:
    client = build_client()

    resolved_type = owner_type or detect_owner_type(client, owner)
    print(f"Project #{number} de '{owner}' ({resolved_type}); lendo itens...")

    project_meta, nodes = fetch_items(client, owner, number, resolved_type)
    snapshot_at = datetime.now(timezone.utc)
    rows = [flatten_item(node, project_meta, sprint, snapshot_at) for node in nodes]

    path = write_snapshot(rows, sprint, snapshot_at.date())
    diagnosis = diagnose(rows)

    print(f"\nQuadro .......: {project_meta.get('title')} ({project_meta.get('url')})")
    print(f"Snapshot .....: {path}")
    print(f"Historico ....: {HISTORY_FILE}")
    print_diagnosis(diagnosis)

    (SNAPSHOTS_DIR / f"{snapshot_at.date().isoformat()}_diagnostico.json").write_text(
        json.dumps(diagnosis, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Exporta os itens do GitHub Projects (v2) do grupo para CSV.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--owner", required=True, help="login do dono do Project")
    parser.add_argument("--number", required=True, type=int, help="numero do Project")
    parser.add_argument(
        "--sprint",
        default="",
        help="rotulo da sprint gravado no snapshot (ex.: Lab01S01)",
    )
    parser.add_argument(
        "--owner-type",
        choices=("user", "organization"),
        default=None,
        help="forca o tipo do dono em vez de detectar automaticamente",
    )
    args = parser.parse_args(argv)

    try:
        run(args.owner, args.number, args.sprint, args.owner_type)
    except (GitHubAPIError, RuntimeError) as exc:
        print(f"\nErro: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
