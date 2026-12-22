import json

import numpy as np
import pytest
from qdrant_client import QdrantClient

import embed_to_qdrant
import rag_system
from insa_assistant import assistant as assistant_module
from insa_assistant.assistant import INSAAssistant
from insa_assistant.chunking import Chunker
from insa_assistant.vector_store import VectorStore, VectorStoreError


class FakeEmbedder:
    """Vecteur = fréquence des lettres : deux textes proches ont des vecteurs proches."""

    def __init__(self, dimension=26):
        self.dimension = dimension

    def encode(self, texts, **_):
        vectors = np.array([[t.lower().count(chr(97 + i % 26)) + 0.01 for i in range(self.dimension)] for t in texts])
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


@pytest.fixture
def client():
    return QdrantClient(":memory:")


@pytest.fixture
def store(client):
    store = VectorStore(client=client, embedder=FakeEmbedder())
    store.ensure_collection()
    return store


def write_doc(path, content):
    path.write_text(json.dumps({"filename": "a.txt", "filepath": "c/a.txt", "filetype": "text",
                                "metadata": {}, "content": content}), encoding="utf-8")
    return path


def test_reindexing_replaces_instead_of_duplicating(tmp_path, store):
    chunker = Chunker(100, 10)
    path = write_doc(tmp_path / "a.json", "Le serveur Apache écoute sur le port 80. " * 10)
    first = embed_to_qdrant.index_file(path, chunker, store)
    assert embed_to_qdrant.index_file(path, chunker, store) == first > 1
    assert store.client.count(store.collection).count == first
    write_doc(path, "Un document devenu bien plus court, mais toujours supérieur au minimum.")
    embed_to_qdrant.index_file(path, chunker, store)
    assert store.client.count(store.collection).count == 1


def test_model_mismatch_is_explained(client, store):
    other = VectorStore(client=client, embedder=FakeEmbedder(30), embedding_model="autre")
    with pytest.raises(VectorStoreError, match="26-d.*30-d.*--recreate"):
        INSAAssistant(store=other)
    other.ensure_collection(recreate=True)
    INSAAssistant(store=other)


def test_missing_collection_is_explained(client):
    with pytest.raises(VectorStoreError, match="not found"):
        INSAAssistant(store=VectorStore(client=client, embedder=FakeEmbedder()))


@pytest.fixture
def assistant(store):
    for name, text in (("apache.txt", "apache apache serveur"), ("jazz.txt", "zzz jjj")):
        store.replace_document(name, [{"text": text, "source_file": name, "source_path": name, "page": 2}])
    return INSAAssistant(store=store, top_k=1)


def fake_ollama(monkeypatch, behaviours):
    calls = []

    def chat(model, messages):
        calls.append(model)
        result = behaviours[model]
        if isinstance(result, Exception):
            raise result
        return {"message": {"content": result}}
    monkeypatch.setattr(assistant_module.ollama, "chat", chat)
    return calls


def test_answer_and_sources(assistant, monkeypatch):
    fake_ollama(monkeypatch, {"phi": "Voici {la} réponse"})
    output = rag_system.answer(assistant, "apache serveur {x}")
    assert "Voici {la} réponse" in output and "apache.txt (page 2) - Score:" in output
    assert "jazz" not in output
    assert "[Source: apache.txt (page 2)]" in rag_system.answer(assistant, "apache", context_only=True)


def test_falls_back_and_reports_the_model_really_used(assistant, monkeypatch):
    calls = fake_ollama(monkeypatch, {"phi": RuntimeError("not found"), "mistral": "ok"})
    result = assistant.generate_answer("q", assistant.retrieve_documents("apache"))
    assert (calls, result["model"], result["answer"]) == (["phi", "mistral"], "mistral", "ok")


def test_unreachable_ollama_is_not_retried(assistant, monkeypatch):
    calls = fake_ollama(monkeypatch, {"phi": ConnectionError("refused")})
    result = assistant.generate_answer("q", assistant.retrieve_documents("apache"))
    assert calls == ["phi"] and result["model"] is None
    assert "refused" in result["answer"] and "apache apache serveur" in result["answer"]
    assert assistant.generate_answer("q", [])["model"] is None
