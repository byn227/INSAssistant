"""Lecture, écriture et validation des documents JSON de Data_json/."""

import json
import os
from pathlib import Path
from typing import Any, List

REPORT_NAME = "conversion_report.json"

# Fichiers JSON présents dans Data_json/ qui ne sont pas des documents de cours
NON_DOCUMENT_FILES = {
    REPORT_NAME,
    "missing_conversions.json",
    "training_data_pages.json",
    "training_data_from_json.json",
}

MIN_JSON_CHARS = 100


class InvalidDocument(ValueError):
    """Le fichier JSON est tronqué, illisible ou vide."""


def iter_documents(directory: Path) -> List[Path]:
    """Liste triée des documents JSON d'un dossier (récursif)."""
    if not directory.is_dir():
        raise FileNotFoundError(f"Directory not found: {directory}")
    return sorted(p for p in directory.rglob("*.json") if p.name not in NON_DOCUMENT_FILES)


def read_document(path: Path) -> Any:
    """Charge un document ; lève InvalidDocument s'il est corrompu."""
    try:
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise InvalidDocument(f"Not UTF-8: {e}") from e
    if len(content) < MIN_JSON_CHARS:
        raise InvalidDocument(f"Too small (< {MIN_JSON_CHARS} characters)")
    try:
        data = json.loads(content)
    except json.JSONDecodeError as e:
        raise InvalidDocument(f"JSON decode error: {e}") from e
    if isinstance(data, dict) and len(data) < 2:
        raise InvalidDocument("Empty or incomplete")
    return data


def write_json(path: Path, data: Any) -> None:
    """Écrit via un fichier temporaire : une interruption ne tronque jamais `path`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
