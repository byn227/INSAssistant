"""Répare les accents et mots cassés par l'extraction PDF/Word dans Data_json/."""

import argparse
import sys
from pathlib import Path

from tqdm import tqdm

import _bootstrap  # noqa: F401
from insa_assistant.config import add_json_dir_argument
from insa_assistant.json_store import InvalidDocument, iter_documents, read_document, write_json
from insa_assistant.text_cleaning import clean_document, repair_french

SAMPLES = [
    "Outline\n1Plan du Cours\n2Qu'est-ce qu'un r´ eseau?\n3Le Mod` ele OSI\n4Adresses sur le r´ eseau\n"
    "5Encapsulage/D´ ecapsulage\n6Conclusion\n2/41 Adrien Boiret - September 4, 2025",
    "Syst  eme d'exploitation",
    "Th  eor  eme de Python",
    "R  eseau TCP/IP et don  nees",
]


def clean_directory(directory: Path) -> int:
    """Nettoie chaque document sur place ; renvoie le nombre d'échecs."""
    files = iter_documents(directory)
    errors = []
    for path in tqdm(files, desc="Cleaning"):
        try:
            write_json(path, clean_document(read_document(path)))
        except (InvalidDocument, OSError) as e:
            errors.append(f"{path.relative_to(directory)}: {e}")

    print(f"✅ Cleaned: {len(files) - len(errors)}, failed: {len(errors)}")
    for error in errors:
        print(f"   - {error}")
    return len(errors)


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean text in JSON files")
    add_json_dir_argument(parser)
    parser.add_argument('--test', action='store_true', help='Show samples without writing')
    args = parser.parse_args()

    if args.test:
        for text in SAMPLES:
            print(f"Before: {text}\nAfter:  {repair_french(text)}\n")
        return 0
    return 1 if clean_directory(args.dir) else 0


if __name__ == "__main__":
    sys.exit(main())
