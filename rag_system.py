#!/usr/bin/env python3
"""INSA Assistant en ligne de commande : une question (-q) ou un mode interactif."""

import argparse
import sys

from insa_assistant import config
from insa_assistant.assistant import NO_DOCUMENT, INSAAssistant, format_context, format_source
from insa_assistant.console import use_utf8

HELP = """
Commandes disponibles:
  - Posez n'importe quelle question sur vos cours
  - 'quit' ou 'exit' : quitter
  - 'help' : afficher cette aide
"""


def answer(assistant: INSAAssistant, query: str, show_sources: bool = True, context_only: bool = False) -> None:
    """Affiche la réponse à une question au fur et à mesure de sa génération."""
    documents = assistant.retrieve_documents(query)
    if not documents:
        print(NO_DOCUMENT)
        return
    if context_only:
        print(format_context(documents))
        return

    print("=" * 80, "💬 RÉPONSE", "=" * 80, sep="\n")
    stream = assistant.stream_answer(query, documents)
    for piece in stream:
        print(piece, end="", flush=True)
    print(f"\n\n(modèle : {stream.model or 'aucun'})")

    if show_sources:
        print("=" * 80, "📖 SOURCES", "=" * 80, sep="\n")
        for i, doc in enumerate(documents, 1):
            print(f"{i}. {format_source(doc, show_score=True)}")


def interactive(assistant: INSAAssistant, **options) -> None:
    """Boucle de questions/réponses"""
    print("💬 INSA Assistant - Mode Interactif ('help' pour l'aide, 'quit' pour quitter)\n")
    while True:
        try:
            query = input("🎓 Vous: ").strip()
            if query.lower() in ('quit', 'exit', 'q'):
                break
            if query.lower() == 'help':
                print(HELP)
            elif query:
                print()
                answer(assistant, query, **options)
                print()
        except (KeyboardInterrupt, EOFError):
            break
        except Exception as e:
            print(f"\n❌ Erreur: {e}\n")
    print("\n👋 Au revoir!")


def main() -> int:
    parser = argparse.ArgumentParser(description="INSA Assistant - RAG System for INSA documents")
    parser.add_argument('--query', '-q', help='Question to ask (default: interactive mode)')
    config.add_qdrant_arguments(parser)
    parser.add_argument('--embedding-model', default=config.EMBEDDING_MODEL,
                        help='Must be the model used for indexing (default: %(default)s)')
    parser.add_argument('--model', default=config.LLM_MODEL, help='Ollama model (default: %(default)s)')
    parser.add_argument('--top-k', type=int, default=config.TOP_K,
                        help='Number of documents to retrieve (default: %(default)s)')
    parser.add_argument('--min-score', type=float, default=config.MIN_SCORE,
                        help='Ignore documents below this similarity (default: %(default)s)')
    parser.add_argument('--no-sources', action='store_true', help='Hide source documents in output')
    parser.add_argument('--context-only', action='store_true',
                        help='Print the retrieved context without calling the LLM')
    args = parser.parse_args()
    use_utf8()

    print("🚀 Initializing INSA Assistant...")
    try:
        assistant = INSAAssistant(args.host, args.port, args.collection, args.embedding_model,
                                  args.model, args.top_k, args.min_score)
        options = dict(show_sources=not args.no_sources, context_only=args.context_only)
        if args.query:
            answer(assistant, args.query, **options)
        else:
            interactive(assistant, **options)
    except Exception as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
