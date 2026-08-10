"""Documentos GraphQL usados no laboratorio.

Todas as consultas foram escritas manualmente contra o schema publico da API
v4 do GitHub. Cada campo aqui presente corresponde a uma metrica exigida por
alguma das questoes de pesquisa (ou a um dado de contexto usado na validacao).

Mapa campo -> questao de pesquisa:

    createdAt ................................ RQ01 (idade do repositorio)
    pullRequests(states: MERGED).totalCount .. RQ02 (pull requests aceitas)
    releases.totalCount ...................... RQ03 (total de releases)
    updatedAt / pushedAt ..................... RQ04 (tempo ate a atualizacao)
    primaryLanguage.name ..................... RQ05 e RQ07 (linguagem primaria)
    issues.totalCount / issues(states: CLOSED) RQ06 (razao de issues fechadas)
"""

from __future__ import annotations

# --------------------------------------------------------------------------- #
# Parte 1 - mineracao dos repositorios mais populares
# --------------------------------------------------------------------------- #

SEARCH_REPOSITORIES = """
query TopRepositories($searchQuery: String!, $pageSize: Int!, $cursor: String) {
  rateLimit {
    limit
    cost
    remaining
    resetAt
  }
  search(query: $searchQuery, type: REPOSITORY, first: $pageSize, after: $cursor) {
    repositoryCount
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      ... on Repository {
        nameWithOwner
        name
        url
        description
        owner {
          login
        }

        # RQ01 - idade do repositorio
        createdAt

        # RQ04 - tempo ate a ultima atualizacao
        updatedAt
        pushedAt

        # RQ05 e RQ07 - linguagem primaria
        primaryLanguage {
          name
        }

        # RQ02 - contribuicao externa aceita
        mergedPullRequests: pullRequests(states: MERGED) {
          totalCount
        }
        allPullRequests: pullRequests {
          totalCount
        }

        # RQ03 - frequencia de releases
        releases {
          totalCount
        }

        # RQ06 - razao de issues fechadas
        allIssues: issues {
          totalCount
        }
        closedIssues: issues(states: CLOSED) {
          totalCount
        }
        openIssues: issues(states: OPEN) {
          totalCount
        }

        # Dados de contexto usados na caracterizacao da amostra
        stargazerCount
        forkCount
        diskUsage
        isArchived
        isFork
        licenseInfo {
          spdxId
        }
        defaultBranchRef {
          name
          target {
            ... on Commit {
              committedDate
            }
          }
        }
      }
    }
  }
}
"""


# --------------------------------------------------------------------------- #
# Parte 2 - snapshot do GitHub Projects (v2)
# --------------------------------------------------------------------------- #

_PROJECT_ITEMS_BODY = """
    projectV2(number: $number) {
      title
      number
      url
      items(first: $pageSize, after: $cursor) {
        totalCount
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          id
          type
          createdAt
          updatedAt
          fieldValues(first: 20) {
            nodes {
              ... on ProjectV2ItemFieldSingleSelectValue {
                singleSelectValue: name
                field { ...FieldName }
              }
              ... on ProjectV2ItemFieldTextValue {
                textValue: text
                field { ...FieldName }
              }
              ... on ProjectV2ItemFieldNumberValue {
                numberValue: number
                field { ...FieldName }
              }
              ... on ProjectV2ItemFieldDateValue {
                dateValue: date
                field { ...FieldName }
              }
              ... on ProjectV2ItemFieldIterationValue {
                iterationValue: title
                startDate
                duration
                field { ...FieldName }
              }
            }
          }
          content {
            __typename
            ... on Issue {
              number
              title
              url
              # 'state' precisa de apelido distinto em cada membro da uniao:
              # Issue.state e do tipo IssueState e PullRequest.state e do tipo
              # PullRequestState. Dois campos com o mesmo nome de resposta e
              # tipos escalares diferentes reprovam na validacao do GraphQL.
              issueState: state
              createdAt
              closedAt
              assignees(first: 10) { nodes { login } }
              labels(first: 20) { nodes { name } }
              milestone { title }
            }
            ... on PullRequest {
              number
              title
              url
              pullRequestState: state
              createdAt
              closedAt
              mergedAt
              assignees(first: 10) { nodes { login } }
              labels(first: 20) { nodes { name } }
            }
            ... on DraftIssue {
              title
              createdAt
            }
          }
        }
      }
    }
"""

_FIELD_NAME_FRAGMENT = """
fragment FieldName on ProjectV2FieldConfiguration {
  ... on ProjectV2Field { name }
  ... on ProjectV2IterationField { name }
  ... on ProjectV2SingleSelectField { name }
}
"""


def project_items_query(owner_type: str) -> str:
    """Monta a consulta de itens do Project para um dono usuario ou organizacao.

    O schema do GitHub expoe ``projectV2`` sob ``user`` e sob ``organization``,
    mas nao ha um tipo comum que aceite os dois; por isso o mesmo corpo e
    reaproveitado trocando apenas a raiz da consulta.
    """
    if owner_type not in {"user", "organization"}:
        raise ValueError("owner_type deve ser 'user' ou 'organization'")

    return f"""
query ProjectSnapshot($owner: String!, $number: Int!, $pageSize: Int!, $cursor: String) {{
  rateLimit {{
    limit
    cost
    remaining
    resetAt
  }}
  {owner_type}(login: $owner) {{
    login
{_PROJECT_ITEMS_BODY}
  }}
}}
{_FIELD_NAME_FRAGMENT}
"""


OWNER_TYPE_PROBE = """
query OwnerType($login: String!) {
  repositoryOwner(login: $login) {
    __typename
    login
  }
}
"""


# --------------------------------------------------------------------------- #
# Parte 2 - criacao de Issues e vinculo com o Project
# --------------------------------------------------------------------------- #

REPOSITORY_CONTEXT = """
query RepositoryContext($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    id
    nameWithOwner
    labels(first: 100) {
      nodes { id name }
    }
    assignableUsers(first: 100) {
      nodes { id login }
    }
    issues(first: 100, orderBy: {field: CREATED_AT, direction: DESC}) {
      nodes { number title }
    }
  }
}
"""

def project_fields_query(owner_type: str) -> str:
    """Consulta o identificador do Project e a configuracao do campo Status."""
    if owner_type not in {"user", "organization"}:
        raise ValueError("owner_type deve ser 'user' ou 'organization'")

    return f"""
query ProjectFields($owner: String!, $number: Int!) {{
  {owner_type}(login: $owner) {{
    projectV2(number: $number) {{
      id
      title
      url
      fields(first: 50) {{
        nodes {{
          ... on ProjectV2FieldCommon {{
            id
            name
          }}
          ... on ProjectV2SingleSelectField {{
            id
            name
            options {{ id name }}
          }}
        }}
      }}
    }}
  }}
}}
"""


CREATE_ISSUE = """
mutation CreateIssue(
  $repositoryId: ID!
  $title: String!
  $body: String
  $assigneeIds: [ID!]
  $labelIds: [ID!]
) {
  createIssue(input: {
    repositoryId: $repositoryId
    title: $title
    body: $body
    assigneeIds: $assigneeIds
    labelIds: $labelIds
  }) {
    issue {
      id
      number
      title
      url
    }
  }
}
"""

ADD_ITEM_TO_PROJECT = """
mutation AddItem($projectId: ID!, $contentId: ID!) {
  addProjectV2ItemById(input: {projectId: $projectId, contentId: $contentId}) {
    item { id }
  }
}
"""

SET_SINGLE_SELECT_FIELD = """
mutation SetStatus($projectId: ID!, $itemId: ID!, $fieldId: ID!, $optionId: String!) {
  updateProjectV2ItemFieldValue(input: {
    projectId: $projectId
    itemId: $itemId
    fieldId: $fieldId
    value: {singleSelectOptionId: $optionId}
  }) {
    projectV2Item { id }
  }
}
"""
