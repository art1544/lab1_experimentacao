"""Criacao das Issues do laboratorio e vinculo ao Project - Parte 2, itens 2 e 5.

Le um arquivo de backlog em JSON, cria uma Issue de verdade para cada tarefa
(nao um rascunho), atribui um responsavel e adiciona o cartao ao Project ja na
coluna indicada. Tudo por mutations GraphQL escritas pelo grupo.

Por seguranca o script roda em modo de simulacao: sem a opcao ``--aplicar`` ele
apenas mostra o que faria, sem escrever nada no GitHub.

Uso:
    python -m src.bootstrap_issues --repo meu-usuario/lab-les --project 3
    python -m src.bootstrap_issues --repo meu-usuario/lab-les --project 3 --aplicar
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from . import config, queries
from .github_client import GitHubAPIError, GitHubGraphQLClient, build_client
from .project_snapshot import STATUS_FIELD, detect_owner_type

BACKLOG_FILE = config.DOCS_DIR / "backlog_lab01.json"


# --------------------------------------------------------------------------- #
# Leitura do backlog
# --------------------------------------------------------------------------- #


def load_backlog(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise SystemExit(f"Backlog nao encontrado: {path}")

    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)

    tarefas = payload.get("tarefas") if isinstance(payload, dict) else payload
    if not isinstance(tarefas, list) or not tarefas:
        raise SystemExit(f"Nenhuma tarefa encontrada em {path}")

    for indice, tarefa in enumerate(tarefas, start=1):
        if not tarefa.get("titulo"):
            raise SystemExit(f"Tarefa {indice} do backlog esta sem 'titulo'.")

    return tarefas


# --------------------------------------------------------------------------- #
# Contexto remoto
# --------------------------------------------------------------------------- #


def fetch_repository_context(
    client: GitHubGraphQLClient, owner: str, name: str
) -> dict[str, Any]:
    data = client.execute(queries.REPOSITORY_CONTEXT, {"owner": owner, "name": name})
    repository = data.get("repository")
    if not repository:
        raise GitHubAPIError(f"repositorio '{owner}/{name}' nao encontrado")

    return {
        "id": repository["id"],
        "labels": {
            node["name"].casefold(): node["id"]
            for node in (repository.get("labels") or {}).get("nodes") or []
        },
        "users": {
            node["login"].casefold(): node["id"]
            for node in (repository.get("assignableUsers") or {}).get("nodes") or []
        },
        "existing_titles": {
            node["title"].strip().casefold()
            for node in (repository.get("issues") or {}).get("nodes") or []
        },
    }


def fetch_project_context(
    client: GitHubGraphQLClient, owner: str, number: int, owner_type: str
) -> dict[str, Any]:
    data = client.execute(
        queries.project_fields_query(owner_type), {"owner": owner, "number": number}
    )
    project = (data.get(owner_type) or {}).get("projectV2")
    if not project:
        raise GitHubAPIError(
            f"Project numero {number} nao encontrado para '{owner}'. "
            "Verifique o numero e os escopos 'project' do token."
        )

    status_options: dict[str, str] = {}
    status_field_id = ""
    for field in (project.get("fields") or {}).get("nodes") or []:
        if not field:
            continue
        if field.get("name") == STATUS_FIELD:
            status_field_id = field.get("id", "")
            for option in field.get("options") or []:
                status_options[option["name"].casefold()] = option["id"]

    return {
        "id": project["id"],
        "title": project.get("title"),
        "url": project.get("url"),
        "status_field_id": status_field_id,
        "status_options": status_options,
    }


# --------------------------------------------------------------------------- #
# Criacao
# --------------------------------------------------------------------------- #


def create_task(
    client: GitHubGraphQLClient,
    tarefa: dict[str, Any],
    repository: dict[str, Any],
    project: dict[str, Any],
) -> dict[str, Any]:
    """Cria a Issue, adiciona ao Project e posiciona na coluna indicada."""
    assignee_ids = []
    login = (tarefa.get("responsavel") or "").casefold()
    if login:
        user_id = repository["users"].get(login)
        if user_id:
            assignee_ids.append(user_id)

    label_ids = [
        repository["labels"][nome.casefold()]
        for nome in tarefa.get("labels") or []
        if nome.casefold() in repository["labels"]
    ]

    issue = client.execute(
        queries.CREATE_ISSUE,
        {
            "repositoryId": repository["id"],
            "title": tarefa["titulo"],
            "body": tarefa.get("descricao", ""),
            "assigneeIds": assignee_ids,
            "labelIds": label_ids,
        },
    )["createIssue"]["issue"]

    item = client.execute(
        queries.ADD_ITEM_TO_PROJECT,
        {"projectId": project["id"], "contentId": issue["id"]},
    )["addProjectV2ItemById"]["item"]

    coluna = (tarefa.get("coluna") or "Backlog").casefold()
    option_id = project["status_options"].get(coluna)
    if option_id and project["status_field_id"]:
        client.execute(
            queries.SET_SINGLE_SELECT_FIELD,
            {
                "projectId": project["id"],
                "itemId": item["id"],
                "fieldId": project["status_field_id"],
                "optionId": option_id,
            },
        )

    return {"issue": issue, "coluna_aplicada": bool(option_id)}


# --------------------------------------------------------------------------- #
# Verificacoes previas
# --------------------------------------------------------------------------- #


def report_problems(
    tarefas: list[dict[str, Any]],
    repository: dict[str, Any],
    project: dict[str, Any],
) -> list[str]:
    """Aponta o que impediria a criacao antes de qualquer escrita."""
    problemas: list[str] = []

    if not project["status_field_id"]:
        problemas.append(
            f"O Project nao tem um campo '{STATUS_FIELD}'; as colunas nao serao aplicadas."
        )

    for tarefa in tarefas:
        titulo = tarefa["titulo"]

        if titulo.strip().casefold() in repository["existing_titles"]:
            problemas.append(f"Ja existe uma Issue com o titulo '{titulo}'.")

        responsavel = (tarefa.get("responsavel") or "").casefold()
        if not responsavel:
            problemas.append(f"'{titulo}' esta sem responsavel (campo 'responsavel').")
        elif responsavel not in repository["users"]:
            problemas.append(
                f"'{titulo}': o login '{tarefa['responsavel']}' nao pode receber "
                f"atribuicao neste repositorio (adicione a pessoa como colaboradora)."
            )

        coluna = (tarefa.get("coluna") or "Backlog").casefold()
        if project["status_options"] and coluna not in project["status_options"]:
            problemas.append(
                f"'{titulo}': a coluna '{tarefa.get('coluna')}' nao existe no Project. "
                f"Colunas disponiveis: "
                f"{', '.join(sorted(project['status_options'])) or 'nenhuma'}."
            )

        for label in tarefa.get("labels") or []:
            if label.casefold() not in repository["labels"]:
                problemas.append(
                    f"'{titulo}': o rotulo '{label}' nao existe no repositorio "
                    f"e sera ignorado."
                )

    return problemas


# --------------------------------------------------------------------------- #
# Execucao
# --------------------------------------------------------------------------- #


def run(
    repo: str,
    project_number: int,
    backlog_path: Path,
    aplicar: bool,
    owner_type: str | None,
) -> int:
    if "/" not in repo:
        raise SystemExit("--repo deve estar no formato dono/repositorio")
    owner, name = repo.split("/", 1)

    tarefas = load_backlog(backlog_path)
    client = build_client()

    resolved_type = owner_type or detect_owner_type(client, owner)
    repository = fetch_repository_context(client, owner, name)
    project = fetch_project_context(client, owner, project_number, resolved_type)

    print(f"Repositorio ..: {repo}")
    print(f"Project ......: {project['title']} ({project['url']})")
    print(f"Backlog ......: {backlog_path.name} com {len(tarefas)} tarefa(s)\n")

    problemas = report_problems(tarefas, repository, project)
    if problemas:
        print("Pontos de atencao:")
        for problema in problemas:
            print(f"  ! {problema}")
        print()

    bloqueios = [p for p in problemas if "Ja existe uma Issue" in p or "sem responsavel" in p]
    if bloqueios and aplicar:
        print(
            "Criacao interrompida: resolva os pontos acima ou ajuste o backlog.\n"
            "Nada foi escrito no GitHub."
        )
        return 1

    if not aplicar:
        print("Modo de simulacao. Seriam criadas as Issues:\n")
        for indice, tarefa in enumerate(tarefas, start=1):
            print(
                f"  {indice:>2}. [{tarefa.get('coluna', 'Backlog'):<8}] "
                f"{tarefa['titulo']}"
            )
            print(
                f"      responsavel: {tarefa.get('responsavel', '-')} | "
                f"rotulos: {', '.join(tarefa.get('labels') or []) or '-'}"
            )
        print("\nRode novamente com --aplicar para criar de fato.")
        return 0

    print("Criando Issues:\n")
    for indice, tarefa in enumerate(tarefas, start=1):
        resultado = create_task(client, tarefa, repository, project)
        issue = resultado["issue"]
        marca = "" if resultado["coluna_aplicada"] else "  (coluna nao aplicada)"
        print(f"  {indice:>2}. #{issue['number']} {issue['title']}{marca}")
        print(f"      {issue['url']}")

    print(
        f"\n{len(tarefas)} Issues criadas e adicionadas ao Project.\n"
        f"Lembre-se de referenciar o numero da Issue em cada commit "
        f"(ex.: 'git commit -m \"#12 implementa consulta GraphQL\"')."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Cria as Issues do laboratorio e as adiciona ao GitHub Projects.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--repo", required=True, help="repositorio no formato dono/nome")
    parser.add_argument("--project", required=True, type=int, help="numero do Project")
    parser.add_argument(
        "--backlog", type=Path, default=BACKLOG_FILE, help="arquivo JSON com as tarefas"
    )
    parser.add_argument(
        "--aplicar",
        action="store_true",
        help="cria de fato as Issues (sem esta opcao, apenas simula)",
    )
    parser.add_argument(
        "--owner-type", choices=("user", "organization"), default=None,
        help="forca o tipo do dono em vez de detectar automaticamente",
    )
    args = parser.parse_args(argv)

    try:
        return run(args.repo, args.project, args.backlog, args.aplicar, args.owner_type)
    except (GitHubAPIError, RuntimeError) as exc:
        print(f"\nErro: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
