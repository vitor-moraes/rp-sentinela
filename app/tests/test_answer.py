from datetime import date

from langchain_core.language_models.fake_chat_models import FakeListChatModel

from sentinela.rag.answer import NOT_FOUND, Answer, answer, build_messages, format_sources
from sentinela.evaluation.triad import abstained
from sentinela.rag.retrieval import Source


def hit(n: int, content: str = "texto") -> Source:
    return Source(
        act_id=n, act_type="portaria", title=f"PORTARIA Nº {n}",
        department="Gabinete do Prefeito", published_on=date(2026, 11, 10), edition="12.518",
        page=2, text=content, chunk_seqs=[0], whole_act=True,
    )  # fmt: skip


def test_sources_are_numbered_from_one_with_their_reference():
    text = format_sources([hit(7, "primeiro"), hit(8, "segundo")])
    assert '<fonte id="1" ref="PORTARIA Nº 7 — DO 12.518 de 2026-11-10, p. 2">' in text
    assert '<fonte id="2"' in text
    assert text.index("primeiro") < text.index("segundo")


def test_messages_handle_no_sources():
    messages = build_messages("pergunta?", [])
    assert "nenhuma fonte encontrada" in messages[1].content


def test_cited_keeps_valid_sources_in_order():
    a = Answer("q", "Foi nomeada [2]. Também [1][2] e [9].", [hit(1), hit(2)])
    assert a.cited == [2, 1]


def test_answer_uses_the_model_reply():
    model = FakeListChatModel(responses=["Resposta [1]."])
    result = answer("q", [hit(1)], model)
    assert result.text == "Resposta [1]."
    assert result.cited == [1]


def test_abstention_is_detected():
    assert abstained(Answer("q", NOT_FOUND, []))
    assert not abstained(Answer("q", "Foi nomeada fulana [1].", [hit(1)]))
