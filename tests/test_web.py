from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import insa_assistant.assistant as assistant_module

APP = str(Path(__file__).resolve().parent.parent / "web_app.py")


@pytest.fixture(autouse=True)
def empty_cache():
    st.cache_resource.clear()


class FakeAssistant:
    created = 0
    calls = []

    def __init__(self, **_):
        FakeAssistant.created += 1

    def retrieve_documents(self, query, limit):
        self.calls.append(limit)
        return [{"source": "cours.pdf", "page": 3, "score": 0.9, "text": "extrait"}]

    def generate_answer(self, query, documents, llm_model):
        self.calls.append(llm_model)
        return {"answer": f"Réponse {llm_model}", "sources": documents, "model": llm_model}


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(assistant_module, "INSAAssistant", FakeAssistant)
    FakeAssistant.created, FakeAssistant.calls = 0, []
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    return app


def rendered(app):
    return "\n".join(m.value for m in app.markdown)


def test_conversation(app):
    app.chat_input[0].set_value("<b>x</b> ?").run()
    assert not app.exception
    assert "&lt;b&gt;x&lt;/b&gt; ?" in rendered(app)
    assert "Réponse phi" in rendered(app) and "cours.pdf (page 3) - Score: 0.900" in rendered(app)
    assert app.metric[0].value == "1"

    app.selectbox[0].set_value("mistral").run()
    app.slider[0].set_value(7).run()
    next(b for b in app.button if "TCP/IP" in b.label).click().run()
    assert FakeAssistant.calls == [3, "phi", 7, "mistral"]
    assert FakeAssistant.created == 1  # changer de LLM ou de top_k ne recharge pas le modèle

    app.checkbox[0].uncheck().run()
    assert "cours.pdf" not in rendered(app)
    next(b for b in app.button if "Effacer" in b.label).click().run()
    assert "Réponse" not in rendered(app)


def test_initialisation_error_is_shown(monkeypatch):
    def fail(**_):
        raise RuntimeError("Qdrant absent")
    monkeypatch.setattr(assistant_module, "INSAAssistant", fail)
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception and "Qdrant absent" in app.error[0].value
