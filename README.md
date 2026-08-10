# Laboratório 01 — Características de repositórios populares

Mineração dos **1.000 repositórios com maior número de estrelas do GitHub** para
responder a sete questões de pesquisa sobre maturidade, contribuição externa,
frequência de releases, atualização, linguagem e saúde das issues — mais o setup
do quadro Kanban do grupo no GitHub Projects.

Disciplina: Laboratório de Experimentação de Software — Engenharia de Software,
6º período.

---

## Como rodar

```bash
# 1. Ambiente
python -m venv .venv
.venv\Scripts\activate                 # Windows
source .venv/bin/activate              # Linux / macOS
pip install -r requirements.txt

# 2. Credencial
copy .env.example .env                 # cp no Linux/macOS
#    edite o .env e cole o token pessoal do GitHub

# 3. Validação em amostra pequena (5 a 10 repositórios)
python -m src.validate_sample --tamanho 8

# 4. Pipeline completo: coleta + análise + gráficos
python -m src.pipeline --limit 1000
```

O token precisa apenas do escopo `public_repo` para a Parte 1. Para a Parte 2
acrescente `read:project` (snapshots) e `project` (criação de Issues).
Passo a passo em [`docs/SETUP_GITHUB_PROJECTS.md`](docs/SETUP_GITHUB_PROJECTS.md).

## Comandos

| Comando | O que faz |
|---|---|
| `python -m src.validate_sample --tamanho 8` | Valida as métricas em 5–10 repositórios e imprime os valores para conferência manual |
| `python -m src.validate_sample --fonte csv` | Revalida os dados já coletados, sem gastar requisições |
| `python -m src.collect_repos --limit 100` | Coleta do **Lab01S01** (100 repositórios) |
| `python -m src.collect_repos --limit 1000` | Coleta do **Lab01S02** (1.000 repositórios, com paginação) |
| `python -m src.collect_repos --limit 1000 --resume` | Retoma uma coleta interrompida do último checkpoint |
| `python -m src.analyze` | Estatísticas das 7 RQs → `results/tables/` e `results/RESULTADOS.md` |
| `python -m src.plots` | Figuras → `results/figures/` |
| `python -m src.pipeline --limit 1000` | Encadeia coleta, análise e gráficos |
| `python -m src.pipeline --pular-coleta` | Refaz só a análise e os gráficos sobre o CSV existente |
| `python -m src.project_snapshot --owner DONO --number N --sprint Lab01S02` | Exporta o quadro Kanban da sprint para CSV |
| `python -m src.bootstrap_issues --repo DONO/REPO --project N` | Simula a criação das Issues do backlog (use `--aplicar` para criar) |

## Estrutura

```
lab1_les/
├── src/
│   ├── config.py             Caminhos, constantes e carga do token
│   ├── github_client.py      Cliente GraphQL próprio (só biblioteca padrão)
│   ├── queries.py            Documentos GraphQL, com o mapa campo → RQ
│   ├── collect_repos.py      Coleta paginada com checkpoint → JSONL e CSV
│   ├── metrics.py            Achatamento dos dados e métricas derivadas
│   ├── analyze.py            Estatísticas das 7 RQs e painel hipótese × resultado
│   ├── nonparametric.py      Mann-Whitney e delta de Cliff sobre numpy
│   ├── plots.py              Figuras do relatório
│   ├── validate_sample.py    Validação em amostra pequena (Lab01S01)
│   ├── project_snapshot.py   Snapshot do GitHub Projects → CSV (Parte 2)
│   ├── bootstrap_issues.py   Criação das Issues e vínculo ao Project
│   └── pipeline.py           Atalho para rodar tudo
│
├── data/
│   ├── reference/            Fonte das "linguagens mais populares" (RQ05/RQ07)
│   ├── raw/                  Resposta bruta da API (JSONL + CSV)
│   ├── processed/            repositories.csv — tabela final da análise
│   └── snapshots/            Fotografias do quadro Kanban, uma por sprint
│
├── results/
│   ├── RESULTADOS.md         Resultados formatados, gerados pelo script
│   ├── resultados.json       Mesmos números em formato consumível
│   ├── tables/               Uma tabela CSV por questão de pesquisa
│   └── figures/              Gráficos
│
└── docs/
    ├── RELATORIO.md              Relatório final
    ├── PROCESSO_KANBAN.md        Colunas, política de WIP e regras do quadro
    ├── SETUP_GITHUB_PROJECTS.md  Passo a passo da Parte 2
    └── backlog_lab01.json        Backlog do laboratório, dividido no trio
```

## Questões de pesquisa

| RQ | Pergunta | Métrica | Campo GraphQL |
|---|---|---|---|
| RQ01 | Sistemas populares são maduros/antigos? | Idade do repositório | `createdAt` |
| RQ02 | Recebem muita contribuição externa? | Pull requests aceitas | `pullRequests(states: MERGED)` |
| RQ03 | Lançam releases com frequência? | Total de releases | `releases` |
| RQ04 | São atualizados com frequência? | Tempo até a última atualização | `updatedAt` / `pushedAt` |
| RQ05 | Usam as linguagens mais populares? | Linguagem primária | `primaryLanguage` |
| RQ06 | Fecham a maior parte das issues? | Issues fechadas ÷ total | `issues` e `issues(states: CLOSED)` |
| RQ07 | A linguagem influencia RQ02, RQ03 e RQ04? | As três métricas por linguagem | — |

## Decisões técnicas

**Cliente próprio, sem biblioteca de API.** O enunciado proíbe bibliotecas de
terceiros que consultem a API do GitHub. O cliente em `src/github_client.py` usa
apenas `urllib.request` da biblioteca padrão. `pandas`, `matplotlib` e `numpy`
entram só na análise de dados já coletados.

**Uma consulta para todas as métricas.** Buscar cada métrica separadamente
produziria valores colhidos em instantes diferentes. Uma consulta única elimina
esse descasamento.

**Página de 25 repositórios.** A API aceita até 100, mas consultas com muitos
campos aninhados estouram o tempo limite nesse volume. Quando ainda assim há
falha, o script reduz a página pela metade e tenta de novo.

**Checkpoint a cada página.** Coletar 1.000 repositórios leva dezenas de
requisições; `--resume` continua de onde parou em vez de refazer tudo.

**Mediana como medida principal.** As distribuições são fortemente assimétricas
— alguns repositórios acumulam dezenas de milhares de pull requests. A média
seria arrastada pelos extremos; ela aparece nas tabelas apenas como contraste.

**Teste não paramétrico na RQ07.** Mann-Whitney com delta de Cliff, implementados
em `src/nonparametric.py`. O valor-p diz se a diferença é distinguível de acaso;
o delta diz se ela é grande o bastante para importar — com centenas de
repositórios por grupo, uma coisa não implica a outra.

**Teto de 1.000 repositórios.** Não é escolha do grupo: a API de busca do GitHub
não devolve mais que 1.000 resultados por expressão de busca.

## Documentação

- [`docs/RELATORIO.md`](docs/RELATORIO.md) — relatório final (hipóteses, metodologia, resultados, discussão)
- [`docs/PROCESSO_KANBAN.md`](docs/PROCESSO_KANBAN.md) — colunas do quadro, limite de WIP e justificativa
- [`docs/SETUP_GITHUB_PROJECTS.md`](docs/SETUP_GITHUB_PROJECTS.md) — passo a passo da Parte 2
