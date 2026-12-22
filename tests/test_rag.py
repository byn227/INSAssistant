import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import ollama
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


class OllamaHandler(BaseHTTPRequestHandler):
    """Serveur Ollama minimal : `replies` associe un modèle à ses lignes NDJSON (None : 404)."""

    def do_POST(self):
        model = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
        self.server.calls.append(model)
        lines = self.server.replies.get(model)
        self.send_response(404 if lines is None else 200)
        self.end_headers()
        for line in lines or [{"error": f"model '{model}' not found"}]:
            self.wfile.write(json.dumps(line).encode() + b"\n")

    def log_message(self, *args):
        pass


def said(*pieces):
    return [{"message": {"role": "assistant", "content": p}} for p in pieces]


@pytest.fixture
def ollama_server(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), OllamaHandler)
    server.calls, server.replies = [], {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = ollama.Client(host=f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(assistant_module.ollama, "chat", client.chat)
    yield server
    server.shutdown()
    server.server_close()


def test_answer_and_sources(assistant, ollama_server, capsys):
    ollama_server.replies = {"phi": said("Voici {la}", " réponse", "")}
    rag_system.answer(assistant, "apache serveur {x}")
    output = capsys.readouterr().out
    assert "Voici {la} réponse" in output and "(modèle : phi)" in output
    assert "apache.txt (page 2) - Score:" in output and "jazz" not in output
    rag_system.answer(assistant, "apache", context_only=True)
    assert "[Source: apache.txt (page 2)]" in capsys.readouterr().out


def test_answer_is_streamed_piece_by_piece(assistant, ollama_server):
    ollama_server.replies = {"phi": said("a", "b", "c")}
    stream = assistant.stream_answer("q", [])
    pieces = iter(stream)
    assert (next(pieces), stream.text, stream.model) == ("a", "a", "phi")
    assert (list(pieces), stream.text) == (["b", "c"], "abc")


@pytest.mark.parametrize("phi", [None, said("")])
def test_falls_back_and_reports_the_model_really_used(assistant, ollama_server, phi):
    ollama_server.replies = {"phi": phi, "mistral": said("ok")}
    stream = assistant.stream_answer("q", [])
    assert "".join(stream) == "ok"
    assert (ollama_server.calls, stream.model) == (["phi", "mistral"], "mistral")


def test_error_after_first_words_keeps_them(assistant, ollama_server):
    ollama_server.replies = {"phi": said("Début") + [{"error": "out of memory"}], "mistral": said("autre")}
    text = "".join(assistant.stream_answer("q", []))
    assert text.startswith("Début") and "interrompue" in text and "out of memory" in text
    assert ollama_server.calls == ["phi"]


def test_unreachable_ollama_shows_excerpts(assistant, monkeypatch):
    calls, client = [], ollama.Client(host="http://127.0.0.1:1", timeout=5)

    def chat(**kwargs):
        calls.append(kwargs["model"])
        return client.chat(**kwargs)
    monkeypatch.setattr(assistant_module.ollama, "chat", chat)
    stream = assistant.stream_answer("q", assistant.retrieve_documents("apache"))
    text = "".join(stream)
    assert calls == ["phi"] and stream.model is None
    assert "injoignable" in text and "apache apache serveur" in text


def test_irrelevant_documents_are_ignored(assistant, capsys):
    assert assistant.retrieve_documents("apache", min_score=0.0)[0]["source"] == "apache.txt"
    assert assistant.retrieve_documents("apache", min_score=0.999) == []
    assistant.min_score = 0.999
    rag_system.answer(assistant, "apache")
    assert "Aucun document pertinent" in capsys.readouterr().out
