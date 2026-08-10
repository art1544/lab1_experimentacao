"""Configuracoes centrais do Laboratorio 01.

Concentra caminhos, constantes de rede e o carregamento do token de acesso
para que nenhum outro modulo precise conhecer detalhes de ambiente.
"""

from __future__ import annotations

import os
from pathlib import Path

# --------------------------------------------------------------------------- #
# Caminhos do projeto
# --------------------------------------------------------------------------- #

ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"
DATA_RAW = DATA_DIR / "raw"
DATA_PROCESSED = DATA_DIR / "processed"

RESULTS_DIR = ROOT / "results"
FIGURES_DIR = RESULTS_DIR / "figures"
TABLES_DIR = RESULTS_DIR / "tables"

DOCS_DIR = ROOT / "docs"

CHECKPOINT_FILE = DATA_RAW / "checkpoint.json"
RAW_JSONL = DATA_RAW / "repositories.jsonl"
REPOSITORIES_CSV = DATA_PROCESSED / "repositories.csv"

# --------------------------------------------------------------------------- #
# API do GitHub
# --------------------------------------------------------------------------- #

GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"
USER_AGENT = "lab01-les-mineracao-repositorios/1.0"

#: Quantidade de repositorios de cada pagina da busca. O endpoint aceita ate
#: 100, mas consultas com muitos campos aninhados costumam estourar o tempo
#: limite do servidor; 25 e o valor que se mostrou estavel nos testes.
DEFAULT_PAGE_SIZE = 25

#: Teto imposto pela propria API de busca do GitHub: uma unica expressao de
#: busca nunca devolve mais do que 1000 resultados paginados.
SEARCH_RESULT_HARD_LIMIT = 1000

#: Filtro de busca. O corte por estrelas apenas reduz o espaco de busca; a
#: ordenacao decrescente garante que os 1000 primeiros resultados sejam
#: exatamente os 1000 repositorios mais populares.
SEARCH_QUERY = "stars:>1000 sort:stars-desc"

DEFAULT_TIMEOUT = 60
MAX_RETRIES = 6
BACKOFF_BASE_SECONDS = 2.0


# --------------------------------------------------------------------------- #
# Token de acesso
# --------------------------------------------------------------------------- #


def load_dotenv(path: Path | None = None) -> None:
    """Carrega pares ``CHAVE=valor`` de um arquivo .env para o ambiente.

    Implementado manualmente para nao adicionar dependencias ao projeto.
    Valores ja presentes no ambiente tem prioridade sobre o arquivo.
    """
    env_path = path or (ROOT / ".env")
    if not env_path.exists():
        return

    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def get_token() -> str:
    """Devolve o token de acesso pessoal do GitHub.

    Procura, nesta ordem: variavel de ambiente ``GITHUB_TOKEN``, variavel
    ``GH_TOKEN`` e, por fim, o arquivo ``.env`` na raiz do projeto.
    """
    load_dotenv()
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise RuntimeError(
            "Token do GitHub nao encontrado.\n"
            "Crie um arquivo .env na raiz do projeto com a linha:\n"
            "    GITHUB_TOKEN=ghp_seu_token_aqui\n"
            "ou defina a variavel de ambiente GITHUB_TOKEN.\n"
            "O token precisa apenas do escopo public_repo (leitura)."
        )
    return token


def ensure_directories() -> None:
    """Cria a arvore de diretorios de saida, caso ainda nao exista."""
    for directory in (
        DATA_RAW,
        DATA_PROCESSED,
        RESULTS_DIR,
        FIGURES_DIR,
        TABLES_DIR,
        DOCS_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)
