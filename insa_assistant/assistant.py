"""Pipeline RAG : recherche dans Qdrant puis génération avec Ollama."""

from typing import Dict, List, Optional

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
        store: Optional[VectorStore] = None,
    ):
        self.store = store or VectorStore(collection_name, qdrant_host, qdrant_port, embedding_model)
        self.store.check_collection()
        self.llm_model = llm_model
        self.top_k = top_k

    def retrieve_documents(self, query: str, limit: Optional[int] = None) -> List[Dict]:
        """Récupère les documents pertinents."""
        return self.store.search(query, self.top_k if limit is None else limit)

    def generate_answer(
        self,
        query: str,
        documents: List[Dict],
        system_prompt: str = SYSTEM_PROMPT,
        llm_model: Optional[str] = None,
    ) -> Dict:
        """Génère une réponse. `model` vaut None si aucun LLM n'a pu répondre."""
        requested = llm_model or self.llm_model
        messages = [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': USER_PROMPT.format(context=format_context(documents), query=query)},
        ]

        errors = []
        for model in dict.fromkeys([requested, config.LLM_FALLBACK_MODEL]):
            try:
                answer = ollama.chat(model=model, messages=messages)['message']['content']
                return {'answer': answer, 'sources': documents, 'model': model}
            except ConnectionError as e:
                # Ollama n'est pas joignable : un autre modèle échouerait aussi
                errors.append(str(e))
                break
            except Exception as e:
                errors.append(f"{model}: {e}")

        return {'answer': self._unavailable_answer(errors, documents), 'sources': documents, 'model': None}

    @staticmethod
    def _unavailable_answer(errors: List[str], documents: List[Dict]) -> str:
        """Réponse de secours : l'erreur et les extraits bruts des documents."""
        parts = ["⚠️ **Erreur LLM** : aucun modèle n'a pu répondre.", *(f"- {e}" for e in errors),
                 f"\nVérifiez qu'Ollama est démarré (`ollama serve`) et qu'un modèle est installé "
                 f"(`ollama pull {config.LLM_MODEL}`)."]
        if documents:
            parts.append("\n**Extraits des documents :**")
            parts += [f"\n*{format_source(d)}*\n\n{d['text'][:EXCERPT_CHARS]}" for d in documents]
        return "\n".join(parts)
