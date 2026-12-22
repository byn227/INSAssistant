"""Convertit tous les documents de Data/ (PDF, Word, code, texte) en JSON dans Data_json/."""

import argparse
import sys
from pathlib import Path

import _bootstrap  # noqa: F401
from insa_assistant.config import DATA_DIR, JSON_DIR, existing_dir
from insa_assistant.converter import UniversalConverter


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert all files (PDF, Word, code, text) to JSON")
    parser.add_argument('--source', type=existing_dir, default=str(DATA_DIR), help='Source directory (default: %(default)s)')
    parser.add_argument('--target', type=Path, default=JSON_DIR, help='Target directory (default: %(default)s)')
    parser.add_argument('--force', action='store_true', help='Re-convert files that already have a JSON')
    parser.add_argument('--no-clean', action='store_true', help='Disable text normalisation')
    args = parser.parse_args()

    UniversalConverter(args.source, args.target, clean_text=not args.no_clean, force=args.force).convert_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
