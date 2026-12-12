import numpy as np
from langchain_core.embeddings import Embeddings

from sentinela.config import Settings
from sentinela.embeddings import OpenRouterEmbeddings
from sentinela.ingestion.chunking import ChunkingConfig, breakpoints, chunk_act, split_sentences


class TopicEmbeddings(Embeddings):
    """Two orthogonal directions: one for water texts, one for school texts."""

    def embed_documents(self, texts):
        out = []
        for t in texts:
            v = np.zeros(1024)
            v[0] = t.count("água")
            v[1] = t.count("escola")
            v[2] = 0.01
            out.append(v.tolist())
        return out

    def embed_query(self, text):
        return self.embed_documents([text])[0]


EMB = OpenRouterEmbeddings(Settings(embedding_dim=1024), inner=TopicEmbeddings())
CONFIG = ChunkingConfig(max_single_chunk=200, min_chunk=50, max_chunk=1_000)


def test_split_sentences_respects_abbreviations():
    text = "Conforme o Art. 5º da Lei nº. 123. O Sr. Fulano assina. Fica revogado."
    assert split_sentences(text) == [
        "Conforme o Art. 5º da Lei nº. 123.",
        "O Sr. Fulano assina.",
        "Fica revogado.",
    ]


def test_short_act_is_one_chunk():
    lines = ["PORTARIA Nº 1", "Nomeia fulano."]
    assert chunk_act(lines, EMB, CONFIG) == ["PORTARIA Nº 1\nNomeia fulano."]


def test_breakpoints_found_where_topic_changes():
    v = np.array([[1, 0], [1, 0], [0, 1], [0, 1]], dtype=float)
    assert breakpoints(v, 50) == [1]


def test_semantic_split_separates_topics():
    water = [f"A falta de água no bairro {i} continua." for i in range(8)]
    school = [f"A escola número {i} abriu as matrículas." for i in range(8)]
    chunks = chunk_act(["DECRETO Nº 9", *water, *school], EMB, CONFIG)

    assert len(chunks) >= 2
    assert not any("água" in c and "escola" in c for c in chunks)
    assert "\n".join(chunks).count("água") == 8


def test_table_act_is_packed_by_lines():
    rows = [f"{i} | {i} | 10,00 | 2,00 | 20,00" for i in range(200)]
    chunks = chunk_act(["EDITAL DE ADJUDICAÇÃO", "LOTE | ITEM | QTDE | VALOR | TOTAL", *rows], EMB, CONFIG)

    assert len(chunks) > 1
    assert all(len(c) <= CONFIG.max_chunk // 2 + CONFIG.min_chunk for c in chunks)
    assert sum(c.count(" | 20,00") for c in chunks) == 200
