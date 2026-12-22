#!/usr/bin/env python3
"""Évalue la recherche de documents sur un jeu de questions annotées."""

import argparse
import sys
from pathlib import Path

from insa_assistant import config
from insa_assistant.console import use_utf8
from insa_assistant.evaluation import compute_metrics, load_questions, run, suggest_min_score, unknown_sources
from insa_assistant.vector_store import VectorStore

QUESTIONS = config.REPO_ROOT / "evaluation" / "questions.json"


def percent(value) -> str:
    return "   -" if value is None else f"{value:4.0%}"


def print_report(results, min_score: float) -> None:
    print(f"\n{'':3}{'score':>5}  question → premier document")
    for r in results:
        rank = r.rank(min_score)
        ok = rank is not None if r.question.sources else r.best_score < min_score
        found = r.documents[0]['source'] if r.documents else '-'
        print(f"{'✅' if ok else '❌'} {r.best_score:.3f}  {r.question.text} → {found}"
              + (f" (attendu au rang {rank})" if rank and rank > 1 else "")
              + (f" (attendu : {', '.join(r.question.sources)})" if r.question.sources and not ok else "")
              + (" (hors sujet)" if not r.question.sources else ""))

    suggested = suggest_min_score(results)
    thresholds = {0.0: "sans seuil", min_score: "actuel"}
    if suggested is not None:
        thresholds.setdefault(suggested, "conseillé")
    print(f"\n{'seuil':>6}  trouvé   MRR  hors sujet rejeté")
    for threshold, label in sorted(thresholds.items()):
        m = compute_metrics(results, threshold)
        print(f"{threshold:6.3f}    {percent(m.hit_rate)}  {percent(m.mrr)}               {percent(m.rejection)}  {label}")
    if suggested is None:
        print("\nAjoutez des questions hors sujet (\"sources\": []) et de cours pour obtenir un seuil conseillé.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate document retrieval on annotated questions")
    parser.add_argument('--questions', type=Path, default=QUESTIONS, help='JSON file (default: %(default)s)')
    config.add_qdrant_arguments(parser)
    parser.add_argument('--embedding-model', default=config.EMBEDDING_MODEL,
                        help='Must be the model used for indexing (default: %(default)s)')
    parser.add_argument('--top-k', type=int, default=config.TOP_K,
                        help='Number of documents to retrieve (default: %(default)s)')
    parser.add_argument('--min-score', type=float, default=config.MIN_SCORE,
                        help='Similarity threshold to evaluate (default: %(default)s)')
    args = parser.parse_args()
    use_utf8()

    if not args.questions.exists():
        print(f"❌ {args.questions} not found. Copy evaluation/questions.sample.json and adapt it to your courses.",
              file=sys.stderr)
        return 1
    try:
        questions = load_questions(args.questions)
        store = VectorStore(args.collection, args.host, args.port, args.embedding_model)
        store.check_collection()
        if missing := unknown_sources(store, questions):
            print(f"⚠️  Not in the index, these questions cannot succeed: {', '.join(missing)}")
        print_report(run(store, questions, args.top_k), args.min_score)
    except Exception as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
