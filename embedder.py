"""Text embeddings from the Foundry Local embedding model.

Every vector is L2-normalized here, so a dot product equals cosine similarity.
"""
import numpy as np

import config
from foundry import load_model

BATCH_SIZE = 16


class Embedder:
    def __init__(self):
        self.model = load_model(config.EMBED_MODEL_ALIAS, "Embedding modeli")
        self.client = self.model.get_embedding_client()

    def _encode(self, texts):
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        vectors = []
        for i in range(0, len(texts), BATCH_SIZE):
            response = self.client.generate_embeddings(texts[i:i + BATCH_SIZE])
            vectors.extend(item.embedding for item in response.data)
        matrix = np.asarray(vectors, dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        return matrix / np.clip(norms, 1e-9, None)

    def encode_queries(self, texts):
        """Questions (user questions, record question lines, Turkish aliases)."""
        return self._encode([config.QUERY_PREFIX + t for t in texts])

    def encode_passages(self, texts):
        """Full record texts."""
        return self._encode([config.PASSAGE_PREFIX + t for t in texts])

    def close(self):
        self.model.unload()