"""The digest command line: the review rules, the decisions a reviewer makes, and what is refused before any work."""

import anyio
import pytest

from sentinela import telemetry
from sentinela.digests import cli, runner
from sentinela.errors import QueryError


@pytest.fixture(autouse=True)
def no_global_telemetry(monkeypatch):
    # cli.main sets up and shuts down the process-wide providers, which the telemetry tests share.
    monkeypatch.setattr(telemetry, "setup", lambda *a, **k: False)
    monkeypatch.setattr(telemetry, "shutdown", lambda: None)


def payload(score, failed=()):
    criteria = [{"name": n, "passed": n not in failed, "reason": f"motivo {n}"} for n in ("short_sentences", "length", "citations", "opening", "plain_language")]
    return {
        "topic": "health", "since": "2026-12-10", "until": "2026-12-11", "score": score, "failed": list(failed),
        "criteria": criteria, "text": "Resumo [article 1].", "articles": [{"id": 1, "title": "Água", "url": "u"}],
        "rewrites": 0, "run_id": "r1",
    }


def answers(monkeypatch, *values):
    it = iter(values)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(it))


def test_a_high_score_asks_yes_or_no_and_no_needs_a_reason(monkeypatch, capsys):
    answers(monkeypatch, "s")
    assert cli._decide(payload(4)) == ("approve", None)
    answers(monkeypatch, "n", "   ", "tom muito opinativo")
    assert cli._decide(payload(5)) == ("refuse", "tom muito opinativo")


def test_a_low_score_needs_the_exact_word_and_shows_the_failed_criteria(monkeypatch, capsys):
    answers(monkeypatch, "s", "aprovar")  # 's' is not enough below 4
    assert cli._decide(payload(2, failed=("opening", "plain_language"))) == ("approve", None)
    out = capsys.readouterr().out
    assert "Critérios que falharam: opening, plain_language" in out
    assert "FALHA" in out and "motivo opening" in out


def test_a_low_score_refusal_still_needs_a_reason(monkeypatch):
    answers(monkeypatch, "recusar", "", "abre com detalhe")
    assert cli._decide(payload(3, failed=("opening",))) == ("refuse", "abre com detalhe")


def test_resume_refuses_a_bad_decision_and_a_refusal_without_a_reason_before_touching_the_database():
    with pytest.raises(QueryError, match="approve or refuse"):
        anyio.run(runner.resume, "r1", "talvez")
    with pytest.raises(QueryError, match="needs a reason"):
        anyio.run(runner.resume, "r1", "refuse", "  ")


def test_unpublish_needs_a_reason_and_an_explicit_confirmation(monkeypatch, capsys):
    assert cli.main(["unpublish", "--id", "7", "--reason", " "]) == 2
    assert "reason is required" in capsys.readouterr().err
    answers(monkeypatch, "sim")
    assert cli.main(["unpublish", "--id", "7", "--reason", "fonte errada"]) == 1
    assert "Nada foi despublicado" in capsys.readouterr().out


def test_review_by_id_needs_a_decision_for_a_reason(capsys):
    assert cli.main(["review", "--id", "r1", "--reason", "x"]) == 2
    assert "needs --decision" in capsys.readouterr().err


def test_trace_attributes_describe_the_review_and_the_decision():
    result = {"__interrupt__": [type("I", (), {"value": payload(2, failed=("opening",))})()]}
    attrs = runner.trace_attributes({"run_id": "r1", "status": "awaiting_review"}, result)
    assert attrs["digest.score"] == 2 and attrs["digest.failed"] == "opening" and attrs["digest.articles"] == 1
    decided = runner.trace_attributes({"run_id": "r1", "status": "published", "digest_id": 9}, None, decision="approve")
    assert decided["digest.decision"] == "approve" and decided["digest.id"] == 9
