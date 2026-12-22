"""Pipeline RAG : recherche dans Qdrant puis génération avec Ollama."""

from typing import Dict, Iterator, List, Optional

import httpx
import ollama

from . import config
from .vector_store import VectorStore

SYSTEM_PROMPT = """Tu es un assistant pédagogique pour l'INSA Centre Val de Loire. Spécialisé en informatique, réseaux et électronique.

Règles de formatage (IMPORTANT):
1. Utilise TOUJOURS le format Markdown propre
2. Pour les formules mathématiques, utilise la notation LaTeX:
   - Inline: $formule$
   - Block: $$formule$$
3. Structure ta réponse avec:
   - ## Titres de sections
   - **Texte en gras** pour l'emphase
   - Listes à puces (- ou *)
   - Listes numérotées (1., 2., etc.)
4. Ne cite jamais les sources dans la réponse
5. Enrichis avec tes connaissances pour être complet

Exemple de formule: Pour une chaîne de Markov, $P(X_{t+1}=j|X_t=i) = p_{ij}$

Objectif: Réponse claire, bien formatée et pédagogique.
"""

USER_PROMPT = """Contexte (informations de référence):

{context}

Question:
{query}

Explique de manière claire et complète en utilisant Markdown et LaTeX pour les formules. Sans mentionner les sources.
"""

EXCERPT_CHARS = 500

NO_DOCUMENT = "❌ Aucun document pertinent trouvé pour cette question."


def format_source(doc: Dict, show_score: bool = False) -> str:
    """'cours.pdf (page 3) - Score: 0.812'"""
    label = doc['source']
    if doc.get('page'):
        label += f" (page {doc['page']})"
    if show_score:
        label += f" - Score: {doc['score']:.3f}"
    return label


def format_context(documents: List[Dict]) -> str:
    """Assemble les documents récupérés en contexte pour le LLM."""
    return "\n---\n".join(f"[Source: {format_source(d)}]\n{d['text']}\n" for d in documents)


class AnswerStream:
    """Réponse en cours de génération : l'itérer fournit le texte au fur et à mesure.

    `text` contient le texte déjà reçu ; `model` le modèle qui a répondu, ou None si
    aucun LLM n'a pu répondre.
    """

    def __init__(self, messages: List[Dict], models: List[str], documents: List[Dict]):
        self.text = ""
        self.model: Optional[str] = None
        self._messages = messages
        self._models = models
        self._documents = documents

    def __iter__(self) -> Iterator[str]:
        for piece in self._generate():
            self.text += piece
            yield piece

    def _generate(self) -> Iterator[str]:
        errors = []
        for model in self._models:
            try:
                for part in ollama.chat(model=model, messages=self._messages, stream=True):
                    if content := part['message']['content']:
                        self.model = model
                        yield content
                if self.model:
                    return
                errors.append(f"{model}: réponse vide")
            except Exception as e:
                if self.model:
                    # Du texte est déjà affiché : ne pas recommencer avec un autre modèle
                    yield f"\n\n⚠️ **Réponse interrompue** : {e}"
                    return
                # En streaming, ollama laisse passer l'erreur httpx d'origine
                if isinstance(e, (ConnectionError, httpx.ConnectError)):
                    errors.append(f"Ollama est injoignable : {e}")
                    break  # un autre modèle échouerait aussi
                errors.append(f"{model}: {e}")
        yield self._unavailable_answer(errors)

    def _unavailable_answer(self, errors: List[str]) -> str:
        """Réponse de secours : l'erreur et les extraits bruts des documents."""
        parts = ["⚠️ **Erreur LLM** : aucun modèle n'a pu répondre.", *(f"- {e}" for e in errors),
                 f"\nVérifiez qu'Ollama est démarré (`ollama serve`) et qu'un modèle est installé "
                 f"(`ollama pull {config.LLM_MODEL}`)."]
        if self._documents:
            parts.append("\n**Extraits des documents :**")
            parts += [f"\n*{format_source(d)}*\n\n{d['text'][:EXCERPT_CHARS]}" for d in self._documents]
        return "\n".join(parts)


class INSAAssistant:
    """Assistant RAG sur les documents de l'INSA."""

    def __init__(
        self,
        qdrant_host: str = config.QDRANT_HOST,
        qdrant_port: int = config.QDRANT_PORT,
        collection_name: str = config.COLLECTION,
        embedding_model: str = config.EMBEDDING_MODEL,
        llm_model: str = config.LLM_MODEL,
        top_k: int = config.TOP_K,
        min_score: float = config.MIN_SCORE,
        store: Optional[VectorStore] = None,
    ):
        self.store = store or VectorStore(collection_name, qdrant_host, qdrant_port, embedding_model)
        self.store.check_collection()
        self.llm_model = llm_model
        self.top_k = top_k
        self.min_score = min_score

    def retrieve_documents(self, query: str, limit: Optional[int] = None,
                           min_score: Optional[float] = None) -> List[Dict]:
        """Documents pertinents ; liste vide si aucun n'atteint `min_score`."""
        return self.store.search(query, self.top_k if limit is None else limit,
                                 self.min_score if min_score is None else min_score)

    def stream_answer(
        self,
        query: str,
        documents: List[Dict],
        system_prompt: str = SYSTEM_PROMPT,
        llm_model: Optional[str] = None,
    ) -> AnswerStream:
        """Prépare la réponse du LLM ; la génération a lieu pendant l'itération."""
        messages = [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': USER_PROMPT.format(context=format_context(documents), query=query)},
        ]
        models = list(dict.fromkeys([llm_model or self.llm_model, config.LLM_FALLBACK_MODEL]))
        return AnswerStream(messages, models, documents)
