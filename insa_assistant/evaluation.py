"""Mesure de la qualité de la recherche sur un jeu de questions annotées.

Seule la recherche est évaluée (pas le texte du LLM) : c'est rapide et reproductible.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .vector_store import VectorStore


@dataclass
class Question:
    text: str
    sources: List[str]  # documents attendus ; vide si la question est hors sujet


@dataclass
class Result:
    question: Question
    documents: List[Dict]  # par score décroissant, sans seuil

    @property
    def best_score(self) -> float:
        return self.documents[0]['score'] if self.documents else 0.0

    def rank(self, min_score: float) -> Optional[int]:
        """Rang (dès 1) du premier document attendu, None s'il manque ou est sous le seuil."""
        for rank, doc in enumerate(self.documents, 1):
            if doc['score'] >= min_score and any(matches(doc['path'], s) for s in self.question.sources):
                return rank
        return None


@dataclass
class Metrics:
    """Moyennes entre 0 et 1 ; None si aucune question de ce type."""
    hit_rate: Optional[float]   # questions de cours dont un document attendu est trouvé
    mrr: Optional[float]        # idem, pondéré par 1/rang
    rejection: Optional[float]  # questions hors sujet correctement laissées sans document


def matches(path: str, expected: str) -> bool:
    """'TD1.pdf' ou 'Reseaux/TD1.pdf' désignent 'INSA/Reseaux/TD1.pdf'."""
    path, expected = (p.replace('\\', '/').casefold() for p in (path, expected))
    return path == expected or path.endswith('/' + expected)


def load_questions(path: Path) -> List[Question]:
    data = json.loads(path.read_text(encoding='utf-8'))
    questions = []
    for i, item in enumerate(data, 1):
        if not isinstance(item, dict) or not item.get('question') or not isinstance(item.get('sources'), list):
            raise ValueError(f"{path}, entry {i}: expected {{\"question\": \"...\", \"sources\": [\"file.pdf\"]}}")
        questions.append(Question(item['question'], item['sources']))
    if not questions:
        raise ValueError(f"{path}: no questions")
    return questions


def unknown_sources(store: VectorStore, questions: Iterable[Question]) -> List[str]:
    """Documents attendus absents de l'index : faute de frappe ou document non indexé."""
    indexed = store.source_paths()
    expected = {s for q in questions for s in q.sources}
    return sorted(s for s in expected if not any(matches(path, s) for path in indexed))


def run(store: VectorStore, questions: Iterable[Question], top_k: int) -> List[Result]:
    return [Result(q, store.search(q.text, top_k)) for q in questions]


def _mean(values: List[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def compute_metrics(results: List[Result], min_score: float) -> Metrics:
    ranks = [r.rank(min_score) for r in results if r.question.sources]
    return Metrics(
        hit_rate=_mean([float(rank is not None) for rank in ranks]),
        mrr=_mean([1 / rank if rank else 0.0 for rank in ranks]),
        rejection=_mean([float(r.best_score < min_score) for r in results if not r.question.sources]),
    )


def suggest_min_score(results: List[Result]) -> Optional[float]:
    """Seuil maximisant hit_rate + rejection ; None sans les deux types de questions.

    À égalité, le plus bas : mieux vaut un document de trop qu'une réponse manquée.
    """
    scores = sorted({round(d['score'], 4) for r in results for d in r.documents})
    candidates = [0.0] + [round((a + b) / 2, 3) for a, b in zip(scores, scores[1:])]

    def quality(min_score: float) -> float:
        metrics = compute_metrics(results, min_score)
        return metrics.hit_rate + metrics.rejection

    if {bool(r.question.sources) for r in results} != {True, False}:
        return None
    return max(candidates, key=quality)  # max() garde le premier, donc le plus bas
