"""Valeurs par défaut communes à tous les scripts.

L'indexation et la recherche DOIVENT utiliser le même modèle d'embedding :
c'est pourquoi il n'est défini qu'ici.
"""

from argparse import ArgumentTypeError
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = REPO_ROOT / "Data"
JSON_DIR = REPO_ROOT / "Data_json"

QDRANT_HOST = "localhost"
QDRANT_PORT = 6333
COLLECTION = "insa_docs"

EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
CHUNK_SIZE = 512
CHUNK_OVERLAP = 80

LLM_MODEL = "phi"
LLM_FALLBACK_MODEL = "mistral"
LLM_CHOICES = ["phi", "mistral", "llama2", "codellama", "deepseek-coder"]
TOP_K = 3
# Similarité minimale d'un document pour être transmis au LLM. Dépend du modèle
# d'embedding : à recalibrer avec evaluate.py après un changement de modèle.
MIN_SCORE = 0.35


def existing_dir(value: str) -> Path:
    """Type argparse : dossier qui doit exister."""
    path = Path(value)
    if not path.is_dir():
        raise ArgumentTypeError(f"directory not found: {path}")
    return path


def add_json_dir_argument(parser, flag: str = '--dir') -> None:
    """Ajoute l'option désignant le dossier des documents JSON."""
    # Le défaut est une chaîne pour qu'argparse le valide aussi
    parser.add_argument(flag, type=existing_dir, default=str(JSON_DIR), help='JSON directory (default: %(default)s)')


def add_qdrant_arguments(parser) -> None:
    """Ajoute à un ArgumentParser les options communes d'accès à Qdrant."""
    parser.add_argument('--host', default=QDRANT_HOST, help='Qdrant host (default: %(default)s)')
    parser.add_argument('--port', type=int, default=QDRANT_PORT, help='Qdrant port (default: %(default)s)')
    parser.add_argument('--collection', default=COLLECTION, help='Qdrant collection (default: %(default)s)')
