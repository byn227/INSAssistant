"""Réglages de la console communs aux scripts."""

import sys


def use_utf8() -> None:
    """Permet d'afficher emojis et accents sur la console Windows (cp1252 par défaut)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
