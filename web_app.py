"""Interface web Streamlit d'INSA Assistant."""

import html
from pathlib import Path

import streamlit as st

from insa_assistant import config
from insa_assistant.assistant import NO_DOCUMENT, INSAAssistant, format_source

LOGO = Path(__file__).parent / "assets" / "insa_logo.png"

EXAMPLES = {
    "🖥️ Qu'est-ce qu'Apache2 ?": "Qu'est-ce qu'Apache2 et comment l'installer ?",
    "🔐 Expliquer la cryptographie": "Explique-moi les bases de la cryptographie",
    "🌐 Les réseaux TCP/IP": "Comment fonctionne le protocole TCP/IP ?",
}

EXCERPT_CHARS = 300

CSS = """
<style>
    * {
        font-family: 'Segoe UI', 'Arial Unicode MS', 'Helvetica Neue', Arial, sans-serif;
    }
    .main-header {
        text-align: center;
        padding: 1rem 0;
        background: linear-gradient(90deg, #1e3a8a 0%, #3b82f6 100%);
        color: white;
        border-radius: 10px;
        margin-bottom: 2rem;
    }
    .chat-message {
        padding: 1rem;
        border-radius: 10px;
        margin-bottom: 1rem;
        border-left: 4px solid #3b82f6;
        font-family: 'Segoe UI', 'Arial Unicode MS', 'Helvetica Neue', Arial, sans-serif;
        line-height: 1.6;
        color: white;
    }
    .user-message {
        background-color: #1e293b;
        border-left-color: #3b82f6;
    }
    .assistant-message {
        background-color: #0f172a;
        border-left-color: #10b981;
    }
    .stTextInput > div > div > input {
        background-color: #1e293b;
        color: white;
    }
</style>
"""


@st.cache_resource(show_spinner="🚀 Initialisation de l'assistant...")
def load_assistant(host: str, port: int, collection: str) -> INSAAssistant:
    """Charge l'assistant une fois par connexion (le modèle d'embedding est lourd).

    Le LLM, top_k et le score minimal sont passés à chaque question : les changer ne recharge rien.
    """
    return INSAAssistant(qdrant_host=host, qdrant_port=port, collection_name=collection)


def assistant_header() -> None:
    st.markdown('<div class="chat-message assistant-message"><b>🤖 Assistant:</b></div>', unsafe_allow_html=True)


def display_message(message: dict, show_sources: bool) -> None:
    """Affiche un message de la conversation"""
    if message['role'] == "user":
        st.markdown(
            f'<div class="chat-message user-message"><b>🎓 Vous:</b> {html.escape(message["content"])}</div>',
            unsafe_allow_html=True)
        return

    assistant_header()
    st.markdown(message['content'])  # Markdown + LaTeX

    if show_sources and message.get('sources'):
        with st.expander("📚 Sources utilisées"):
            for i, doc in enumerate(message['sources'], 1):
                st.markdown(f"**{i}. {format_source(doc, show_score=True)}**")
                text = doc['text']
                st.text(text[:EXCERPT_CHARS] + "..." if len(text) > EXCERPT_CHARS else text)
                st.divider()


def sidebar() -> dict:
    """Affiche la configuration et renvoie les réglages choisis"""
    with st.sidebar:
        st.header("⚙️ Configuration")

        with st.expander("🔗 Connexion Qdrant"):
            host = st.text_input("Host", value=config.QDRANT_HOST)
            port = st.number_input("Port", value=config.QDRANT_PORT, min_value=1, max_value=65535)
            collection = st.text_input("Collection", value=config.COLLECTION)

        with st.expander("🤖 Modèle LLM"):
            llm_model = st.selectbox(
                "Modèle Ollama", config.LLM_CHOICES, index=config.LLM_CHOICES.index(config.LLM_MODEL),
                help="phi est le plus rapide, mistral offre le meilleur équilibre")
            top_k = st.slider("Nombre de documents", min_value=1, max_value=10, value=config.TOP_K,
                              help="Moins de documents = réponse plus rapide")
            min_score = st.slider("Pertinence minimale", min_value=0.0, max_value=1.0,
                                  value=config.MIN_SCORE, step=0.05,
                                  help="Les documents moins proches de la question sont ignorés")

        st.subheader("🎨 Affichage")
        show_sources = st.checkbox("Afficher les sources", value=True)

        if st.button("🔄 Réinitialiser", type="primary", width="stretch"):
            st.cache_resource.clear()
            st.session_state.clear()
            st.rerun()

        st.divider()
        st.info("💡 **Astuce:**\n"
                "- Posez des questions sur vos cours\n"
                "- L'assistant utilise vos documents pour répondre\n"
                "- Les réponses sont basées sur le contenu indexé")

        st.divider()
        st.caption("📊 Statistiques")
        st.metric("Questions posées", sum(m['role'] == 'user' for m in st.session_state.messages))

    return dict(host=host, port=port, collection=collection,
                llm_model=llm_model, top_k=top_k, min_score=min_score, show_sources=show_sources)


def ask(assistant: INSAAssistant, query: str, messages: list, settings: dict) -> None:
    """Affiche la réponse pendant sa génération, puis l'ajoute à la conversation"""
    documents = assistant.retrieve_documents(query, settings['top_k'], settings['min_score'])
    if not documents:
        messages.append({'role': 'assistant', 'content': NO_DOCUMENT})
        return

    assistant_header()
    stream = assistant.stream_answer(query, documents, llm_model=settings['llm_model'])
    try:
        st.write_stream(iter(stream))
    finally:
        # Streamlit interrompt le script si l'utilisateur clique pendant la génération :
        # le texte déjà reçu est conservé
        if stream.text:
            messages.append({'role': 'assistant', 'content': stream.text, 'sources': documents})


def main() -> None:
    st.set_page_config(page_title="INSA Assistant", page_icon=str(LOGO) if LOGO.exists() else "🎓",
                       layout="wide", initial_sidebar_state="expanded")
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown("""
    <div class="main-header">
        <h1>🎓 INSA Assistant</h1>
        <p>Votre assistant intelligent pour les cours de l'INSA Centre Val de Loire</p>
    </div>
    """, unsafe_allow_html=True)

    messages = st.session_state.setdefault('messages', [])
    settings = sidebar()

    try:
        assistant = load_assistant(settings['host'], settings['port'], settings['collection'])
    except Exception as e:
        st.error(f"❌ Erreur d'initialisation: {e}")
        st.info("**Vérifiez que:**\n"
                "1. Qdrant est démarré: `docker start qdrant`\n"
                "2. Les documents sont indexés: `python3 Convert/embed_to_qdrant.py`")
        st.stop()

    title, clear = st.columns([3, 1])
    title.subheader("💬 Conversation")
    if clear.button("🗑️ Effacer l'historique", width="stretch"):
        messages.clear()

    for message in messages:
        display_message(message, settings['show_sources'])

    st.divider()
    query = None
    with st.expander("💡 Exemples de questions"):
        for column, (label, example) in zip(st.columns(len(EXAMPLES)), EXAMPLES.items()):
            if column.button(label, width="stretch"):
                query = example
    query = st.chat_input("Posez votre question ici...") or query

    if query:
        messages.append({'role': 'user', 'content': query})
        display_message(messages[-1], settings['show_sources'])
        try:
            with st.spinner("🤔 Recherche et génération de la réponse..."):
                ask(assistant, query, messages, settings)
        except Exception as e:
            st.error(f"❌ Erreur lors de la génération de la réponse: {e}")
        else:
            st.rerun()


if __name__ == "__main__":
    main()
