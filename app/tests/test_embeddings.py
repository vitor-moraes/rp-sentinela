import numpy as np
import pytest
from langchain_core.embeddings import Embeddings

from sentinela.config import Settings
from sentinela.embeddings import OpenRouterEmbeddings, truncate_normalize


class Constant(Embeddings):
    def embed_documents(self, texts):
        return [[float(i + 1) for i in range(4096)] for _ in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def test_truncate_normalize_keeps_prefix_and_unit_length():
    out = truncate_normalize([[3.0, 4.0, 99.0]], dim=2)
    assert out.shape == (1, 2)
    np.testing.assert_allclose(out[0], [0.6, 0.8], rtol=1e-6)


def test_truncate_normalize_rejects_short_vectors():
    with pytest.raises(ValueError):
        truncate_normalize([[1.0, 2.0]], dim=4)


def test_openrouter_embeddings_returns_configured_dim():
    emb = OpenRouterEmbeddings(Settings(embedding_dim=1024), inner=Constant())
    vectors = emb.embed_array(["a", "b"])
    assert vectors.shape == (2, 1024)
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1.0, rtol=1e-5)
    assert len(emb.embed_query("a")) == 1024


def test_missing_api_key_is_a_clear_error():
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        OpenRouterEmbeddings(Settings(_env_file=None, openrouter_api_key=None))
