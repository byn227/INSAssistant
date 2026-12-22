"""Liste (et supprime avec --remove) les JSON corrompus de Data_json/."""

import argparse
import sys

from tqdm import tqdm

import _bootstrap  # noqa: F401
from insa_assistant.config import add_json_dir_argument
from insa_assistant.json_store import InvalidDocument, iter_documents, read_document


def main() -> int:
    parser = argparse.ArgumentParser(description="Find corrupted JSON files")
    add_json_dir_argument(parser)
    parser.add_argument('--remove', action='store_true', help='Actually remove files')
    args = parser.parse_args()

    files = iter_documents(args.dir)
    corrupted = []
    for path in tqdm(files, desc="Checking"):
        try:
            read_document(path)
        except InvalidDocument as e:
            corrupted.append(path)
            print(f"   - {path.relative_to(args.dir)}: {e}")

    print(f"Valid: {len(files) - len(corrupted)}, corrupted: {len(corrupted)}")
    if corrupted and args.remove:
        for path in corrupted:
            path.unlink()
        print(f"Removed {len(corrupted)} files. Re-run Convert_all_to_json.py to regenerate them.")
    elif corrupted:
        print("Run with --remove to delete them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
