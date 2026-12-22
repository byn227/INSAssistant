"""Accès à Qdrant et au modèle d'embedding, partagé par l'indexation et la recherche."""

import uuid
from typing import Any, Dict, List, Optional, Set

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, FieldCondition, Filter, FilterSelector, MatchValue, PointStruct, VectorParams,
)

from . import config


class VectorStoreError(RuntimeError):
    """Collection absente ou incompatible avec le modèle d'embedding."""


class VectorStore:
    """Une collection Qdrant et le modèle qui produit ses vecteurs."""

    def __init__(
        self,
        collection: str = config.COLLECTION,
        host: str = config.QDRANT_HOST,
        port: int = config.QDRANT_PORT,
        embedding_model: str = config.EMBEDDING_MODEL,
        client: QdrantClient = None,
        embedder: Any = None,
    ):
        self.collection = collection
        self.embedding_model = embedding_model
        self.client = client or QdrantClient(host=host, port=port)
        if embedder is None:
            # Import tardif : torch est lent à charger et inutile pour les tests
            from sentence_transformers import SentenceTransformer
            embedder = SentenceTransformer(embedding_model)
        self.embedder = embedder
        self.dimension = len(self.embed(["dimension"])[0])

    def embed(self, texts: List[str]) -> List[List[float]]:
        """Textes → vecteurs normalisés."""
        return self.embedder.encode(texts, batch_size=32, normalize_embeddings=True).tolist()

    # --- Collection ---------------------------------------------------------

    def check_collection(self) -> None:
        """Vérifie que la collection existe et a la dimension du modèle courant."""
        if not self.client.collection_exists(self.collection):
            raise VectorStoreError(
                f"Collection '{self.collection}' not found. Run Convert/embed_to_qdrant.py first.")
        vectors = self.client.get_collection(self.collection).config.params.vectors
        size = getattr(vectors, 'size', None)
        if size != self.dimension:
            raise VectorStoreError(
                f"Collection '{self.collection}' holds {size}-d vectors but "
                f"'{self.embedding_model}' produces {self.dimension}-d vectors. "
                "Re-index with Convert/embed_to_qdrant.py --recreate, or select the model used for indexing.")

    def ensure_collection(self, recreate: bool = False) -> None:
        """Crée la collection si besoin ; `recreate` la vide d'abord."""
        exists = self.client.collection_exists(self.collection)
        if exists and recreate:
            self.client.delete_collection(self.collection)
            exists = False
        if exists:
            self.check_collection()
        else:
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(size=self.dimension, distance=Distance.COSINE),
            )

    # --- Écriture / lecture -------------------------------------------------

    def replace_document(self, source_path: str, payloads: List[Dict], batch: int = 100) -> None:
        """Remplace tous les chunks d'un document : réindexer ne crée pas de doublons."""
        vectors = self.embed([p['text'] for p in payloads]) if payloads else []
        self.client.delete(
            collection_name=self.collection,
            points_selector=FilterSelector(filter=Filter(must=[
                FieldCondition(key='source_path', match=MatchValue(value=source_path))])),
            wait=True,
        )
        points = [
            PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{source_path}#{i}")),
                        vector=vector, payload=payload)
            for i, (payload, vector) in enumerate(zip(payloads, vectors))
        ]
        for i in range(0, len(points), batch):
            self.client.upsert(collection_name=self.collection, points=points[i:i + batch], wait=True)

    def source_paths(self) -> Set[str]:
        """Chemins de tous les documents indexés."""
        paths, offset = set(), None
        while True:
            points, offset = self.client.scroll(
                self.collection, limit=1000, offset=offset, with_payload=['source_path'])
            paths.update(p.payload.get('source_path', '') for p in points)
            if offset is None:
                return paths

    def search(self, query: str, limit: int, min_score: Optional[float] = None) -> List[Dict]:
        """Chunks les plus proches de la question, de score au moins `min_score`."""
        points = self.client.query_points(
            collection_name=self.collection, query=self.embed([query])[0], limit=limit,
            score_threshold=min_score).points
        return [{
            'score': p.score,
            'text': p.payload['text'],
            'source': p.payload.get('source_file', 'Unknown'),
            'path': p.payload.get('source_path', ''),
            'page': p.payload.get('page'),
        } for p in points]
