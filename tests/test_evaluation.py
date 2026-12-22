import json

import pytest

import evaluate
from insa_assistant.evaluation import (
    Question, Result, compute_metrics, load_questions, matches, run, suggest_min_score, unknown_sources,
)


def result(sources, *documents):
    return Result(Question("q", sources), [{"path": p, "source": p, "score": s} for p, s in documents])


RESULTS = [
    result(["a.pdf"], ("c/a.pdf", 0.8), ("c/b.pdf", 0.7)),
    result(["a.pdf"], ("c/b.pdf", 0.7), ("c/a.pdf", 0.6)),
    result(["a.pdf"], ("c/b.pdf", 0.9)),
    result([], ("c/a.pdf", 0.3)),
    result([], ("c/a.pdf", 0.5)),
]


def test_metrics():
    m = compute_metrics(RESULTS, 0.4)
    assert (m.hit_rate, m.mrr, m.rejection) == (pytest.approx(2 / 3), pytest.approx(0.5), 0.5)
    assert compute_metrics(RESULTS, 0.65).hit_rate == pytest.approx(1 / 3)
    assert compute_metrics(RESULTS[:1], 0).rejection is None


def test_suggested_threshold_separates_both_kinds():
    assert suggest_min_score(RESULTS) == pytest.approx(0.55)
    assert suggest_min_score(RESULTS[:3]) is None
    assert suggest_min_score(RESULTS[3:]) is None


def test_matches():
    assert matches("INSA\\Reseaux\\TD1.pdf", "reseaux/TD1.pdf")
    assert matches("TD1.pdf", "TD1.pdf")
    assert not matches("INSA/autreTD1.pdf", "TD1.pdf")


def test_load_questions(tmp_path):
    path = tmp_path / "q.json"
    for bad in ([], [{"question": "x"}], [{"question": "x", "sources": "a.pdf"}], ["x"]):
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            load_questions(path)
    sample = load_questions(evaluate.QUESTIONS.with_name("questions.sample.json"))
    assert {bool(q.sources) for q in sample} == {True, False}


def test_run_on_a_real_collection(tmp_path, capsys):
    from qdrant_client import QdrantClient
    from test_rag import FakeEmbedder
    from insa_assistant.vector_store import VectorStore

    store = VectorStore(client=QdrantClient(":memory:"), embedder=FakeEmbedder())
    store.ensure_collection()
    for name, text in (("apache.pdf", "apache apache serveur"), ("jazz.pdf", "zzz jjj")):
        store.replace_document(f"c/{name}", [{"text": text, "source_file": name, "source_path": f"c/{name}"}])
    questions = [Question("serveur apache", ["apache.pdf"]), Question("zzz", ["typo.pdf"]), Question("www", [])]
    assert unknown_sources(store, questions) == ["typo.pdf"]
    results = run(store, questions, 2)
    assert [r.rank(0) for r in results] == [1, None, None]
    evaluate.print_report(results, 0.4)
    assert "apache.pdf" in capsys.readouterr().out
