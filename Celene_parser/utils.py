"""Utilitaires de Celene Parser : journalisation, URL et noms de fichiers."""

import logging
import os
import re
from email.message import Message
from typing import Any, Optional
from urllib.parse import parse_qs, quote, urlparse

CELENE_URL = "https://celene.insa-cvl.fr"

_log = logging.getLogger("celene_parser")
_log.addHandler(logging.StreamHandler())


def set_debug(enabled: bool) -> None:
    """Active ou désactive les messages de debug."""
    _log.setLevel(logging.DEBUG if enabled else logging.WARNING)


set_debug(os.environ.get('DEBUG', 'False').lower() == 'true')


def logger(content: Any) -> None:
    """Journalise un message de debug. Ne jamais y passer d'identifiants ni de cookies."""
    _log.debug("%s", content)


def cas_service_url(base_url: str) -> str:
    """URL de service Celene, encodée pour le paramètre `service` du CAS."""
    return quote(f"{base_url}/login/index.php", safe="")


# Service endpoints pour CAS
CAS_SERVICE_ENUM = {
    "Celene": cas_service_url(CELENE_URL)
}


def query_id(url: str, param: str = "id") -> Optional[int]:
    """Extrait un identifiant numérique des paramètres d'une URL (None si absent)."""
    value = parse_qs(urlparse(url).query).get(param, [""])[0]
    return int(value) if value.isdigit() else None


def sanitize_filename(name: str) -> str:
    """Rend un nom sûr pour le système de fichiers (aucun séparateur de chemin)."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .')
    if len(name) > 200:
        stem, dot, ext = name.rpartition('.')
        # Conserver l'extension : le convertisseur s'en sert pour déterminer le type
        name = f"{stem[:199 - len(ext)]}.{ext}" if dot and len(ext) <= 10 else name[:200]
    return name.strip()


def filename_from_headers(headers) -> Optional[str]:
    """Nom de fichier annoncé par Content-Disposition (formes filename= et filename*=)."""
    header = headers.get("content-disposition")
    if not header:
        return None
    message = Message()
    message["content-disposition"] = header
    filename = message.get_filename()
    if not filename:
        return None
    try:
        # requests décode les en-têtes en latin-1 alors que Moodle envoie de l'UTF-8
        filename = filename.encode('latin-1').decode('utf-8')
    except UnicodeError:
        pass
    return sanitize_filename(filename) or None
