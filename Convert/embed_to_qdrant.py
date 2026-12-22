"""Découpe les documents de Data_json/ et les indexe dans Qdrant."""

import argparse
import sys
from pathlib import Path

import _bootstrap  # noqa: F401
from insa_assistant import config
from insa_assistant.chunking import Chunker, chunk_document
from insa_assistant.json_store import iter_documents, read_document
from insa_assistant.vector_store import VectorStore


def index_file(path: Path, chunker: Chunker, store: VectorStore) -> int:
    """Indexe un document ; renvoie son nombre de chunks."""
    document = read_document(path)
    payloads = chunk_document(document, chunker)
    store.replace_document(document.get('filepath', document.get('filename', 'Unknown')), payloads)
    return len(payloads)


def main() -> int:
    parser = argparse.ArgumentParser(description="JSON → Qdrant Embedder")
    config.add_json_dir_argument(parser, '--source')
    config.add_qdrant_arguments(parser)
    parser.add_argument('--model', default=config.EMBEDDING_MODEL, help='Embedding model (default: %(default)s)')
    parser.add_argument('--chunk-size', type=int, default=config.CHUNK_SIZE)
    parser.add_argument('--overlap', type=int, default=config.CHUNK_OVERLAP)
    parser.add_argument('--limit', type=int, help='Limit number of files')
    parser.add_argument('--recreate', action='store_true', help='Delete the collection and index from scratch')
    args = parser.parse_args()

    try:
        files = iter_documents(args.source)[:args.limit]
        chunker = Chunker(args.chunk_size, args.overlap)
        print(f"Loading {args.model}...")
        store = VectorStore(args.collection, args.host, args.port, args.model)
        store.ensure_collection(recreate=args.recreate)
    except Exception as e:  # Qdrant injoignable, collection incompatible, options invalides...
        print(f"❌ {e}", file=sys.stderr)
        return 1

    total, failed = 0, 0
    for i, path in enumerate(files, 1):
        try:
            count = index_file(path, chunker, store)
        except Exception as e:  # un document en échec ne doit pas arrêter l'indexation
            failed += 1
            print(f"[{i}/{len(files)}] ❌ {path.name}: {e}")
            continue
        total += count
        print(f"[{i}/{len(files)}] {path.name}: {count} chunks")

    print(f"Indexed {len(files) - failed}/{len(files)} files, {total} chunks into '{args.collection}'")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
