"""Détection des problèmes de texte restant dans les documents JSON."""

import re
from pathlib import Path
from typing import Any, Dict, List

from .json_store import InvalidDocument, read_document
from .text_cleaning import MISSING_ACCENTS, text_fields

ENCODING_ISSUES = {
    "detached accent": re.compile(r"[´ˆ¨¸] ?[A-Za-z]|[^\W\d_]` ?[aeuAEU][^\W\d_]"),
    "ligature": re.compile(r"[ﬀ-ﬄ]"),
    "invisible character": re.compile("[\xa0\u200b\ufeff]"),
    "repeated spaces": re.compile(r" {3,}"),
    "repeated newlines": re.compile(r"\n{4,}"),
}


def check_text(text: str) -> List[str]:
    """Liste les problèmes trouvés dans un texte (vide si propre)."""
    issues = [f"{name}: {count}" for name, pattern in ENCODING_ISSUES.items()
              if (count := len(pattern.findall(text)))]
    issues += [f"missing accent: {word}" for pattern, word in MISSING_ACCENTS if pattern.search(text)]
    return issues


def check_file(path: Path) -> Dict[str, Any]:
    """Vérifie les champs de texte d'un document JSON."""
    try:
        document = read_document(path)
    except (InvalidDocument, OSError) as e:
        return {'file': path.name, 'clean': False, 'error': str(e), 'issues': []}

    issues = []
    for container, key, location in text_fields(document):
        if found := check_text(container[key]):
            issues.append({'path': location, 'issues': found, 'sample': container[key][:200]})
    return {'file': path.name, 'clean': not issues, 'issues': issues}
