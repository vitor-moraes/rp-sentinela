import pytest

from sentinela.evaluation.triad import (
    ClaimVerdict,
    ContextVerdict,
    GroundednessVerdict,
    RelevanceVerdict,
    SourceVerdict,
    score_context,
    score_groundedness,
    score_relevance,
)


def test_context_relevance_is_share_of_relevant_sources():
    verdict = ContextVerdict(
        sources=[
            SourceVerdict(source=1, relevant=True, reason="a"),
            SourceVerdict(source=2, relevant=False, reason="b"),
            SourceVerdict(source=3, relevant=True, reason="c"),
            SourceVerdict(source=9, relevant=True, reason="out of range, ignored"),
        ]
    )
    assert score_context(verdict, n_sources=4).value == 0.5


def test_groundedness_is_share_of_supported_claims():
    verdict = GroundednessVerdict(
        claims=[
            ClaimVerdict(claim="x", supported=True, reason=""),
            ClaimVerdict(claim="y", supported=False, reason=""),
        ]
    )
    assert score_groundedness(verdict).value == 0.5


def test_abstention_counts_as_grounded():
    assert score_groundedness(GroundednessVerdict(claims=[])).value == 1.0


@pytest.mark.parametrize("rating, expected", [(1, 0.0), (3, 0.5), (5, 1.0)])
def test_relevance_rating_maps_to_unit_interval(rating, expected):
    assert score_relevance(RelevanceVerdict(rating=rating, reason="")).value == expected


def test_items_sent_as_json_strings_are_accepted():
    verdict = GroundednessVerdict.model_validate(
        {"claims": ['{"claim": "x", "supported": true, "reason": "r"}']}
    )
    assert verdict.claims[0].supported
