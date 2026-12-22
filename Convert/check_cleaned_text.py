"""Signale les problèmes de texte restant dans Data_json/."""

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

from tqdm import tqdm

import _bootstrap  # noqa: F401
from insa_assistant.config import add_json_dir_argument
from insa_assistant.json_store import iter_documents
from insa_assistant.text_quality import check_file

SHOWN_FILES = 5


def check_directory(directory: Path, sample_size: int = None) -> int:
    """Vérifie les documents ; renvoie le nombre de fichiers à problème."""
    files = iter_documents(directory)
    if sample_size:
        files = random.sample(files, min(sample_size, len(files)))

    dirty = [r for r in (check_file(f) for f in tqdm(files, desc="Checking")) if not r['clean']]
    print(f"Clean: {len(files) - len(dirty)} files, dirty: {len(dirty)} files")

    # Nombre de champs touchés par type de problème
    breakdown = Counter(issue.split(':')[0] for r in dirty for field in r['issues'] for issue in field['issues'])
    for issue, count in breakdown.most_common():
        print(f"  - {issue}: {count} fields")

    for result in dirty[:SHOWN_FILES]:
        print(f"\n{result['file']}")
        if 'error' in result:
            print(f"  {result['error']}")
        for field in result['issues'][:2]:
            print(f"  {field['path']}: {', '.join(field['issues'])}\n    {field['sample'][:100]!r}")
    return len(dirty)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check text quality of JSON files")
    add_json_dir_argument(parser)
    parser.add_argument('--sample', type=int, help='Check only N random files')
    parser.add_argument('--file', type=Path, help='Check single file')
    args = parser.parse_args()

    if args.file:
        print(json.dumps(check_file(args.file), indent=2, ensure_ascii=False))
    else:
        check_directory(args.dir, args.sample)
    return 0


if __name__ == "__main__":
    sys.exit(main())
