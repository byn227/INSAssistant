#!/usr/bin/env python3
"""INSA Assistant en ligne de commande : une question (-q) ou un mode interactif."""

import argparse
import sys

from insa_assistant import config
from insa_assistant.assistant import INSAAssistant, format_context, format_source
from insa_assistant.console import use_utf8

HELP = """
Commandes disponibles:
  - Posez n'importe quelle question sur vos cours
  - 'quit' ou 'exit' : quitter
  - 'help' : afficher cette aide
"""


def answer(assistant: INSAAssistant, query: str, show_sources: bool = True, context_only: bool = False) -> str:
    """Répond à une question et met la réponse en forme pour le terminal."""
    documents = assistant.retrieve_documents(query)
    if not documents:
        return "❌ Aucun document pertinent trouvé."
    if context_only:
        return format_context(documents)

    result = assistant.generate_answer(query, documents)
    lines = ["=" * 80, f"💬 RÉPONSE ({result['model'] or 'sans LLM'})", "=" * 80, result['answer']]
    if show_sources:
        lines += ["", "=" * 80, "📖 SOURCES", "=" * 80]
        lines += [f"{i}. {format_source(doc, show_score=True)}" for i, doc in enumerate(documents, 1)]
    return "\n".join(lines)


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
                print(f"\n{answer(assistant, query, **options)}\n")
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
    parser.add_argument('--no-sources', action='store_true', help='Hide source documents in output')
    parser.add_argument('--context-only', action='store_true',
                        help='Print the retrieved context without calling the LLM')
    args = parser.parse_args()
    use_utf8()

    print("🚀 Initializing INSA Assistant...")
    try:
        assistant = INSAAssistant(args.host, args.port, args.collection, args.embedding_model,
                                  args.model, args.top_k)
        options = dict(show_sources=not args.no_sources, context_only=args.context_only)
        if args.query:
            print(answer(assistant, args.query, **options))
        else:
            interactive(assistant, **options)
    except Exception as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
