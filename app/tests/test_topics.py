"""The topic list: shared with the docs, validated strictly."""

import re
from pathlib import Path

import pytest

from sentinela import topics

DOCS = Path(__file__).resolve().parents[2] / "docs" / "sources" / "README.md"


def test_labels_match_the_docs_table():
    table = DOCS.read_text(encoding="utf-8").split("## Same topics, two views", 1)[1]
    labels = re.findall(r"^\| ([^|]+?) \|", table, re.M)
    labels = [label for label in labels if label not in ("Topic", "-------")]
    assert [t.label for t in topics.TOPICS] == labels


def test_six_keys_in_order():
    assert [t.key for t in topics.TOPICS] == [
        "health", "water-sanitation", "infrastructure-works",
        "mobility", "education", "procurement-contracts",
    ]


def test_validate_keeps_order_and_drops_duplicates():
    assert topics.validate(["education", "procurement-contracts", "education"]) == [
        "education", "procurement-contracts",
    ]
    assert topics.validate([]) == []


@pytest.mark.parametrize("bad", [["Education"], ["health", "sports"], ["procurement contracts"]])
def test_validate_rejects_anything_outside_the_list(bad):
    with pytest.raises(ValueError, match="unknown topic"):
        topics.validate(bad)


def test_check_topic_accepts_keys_and_rejects_others():
    from sentinela.errors import QueryError
    from sentinela.topics import check_topic

    assert check_topic(None) is None
    assert check_topic(" Health ") == "health"
    with pytest.raises(QueryError, match="unknown topic 'crime'.*water-sanitation"):
        check_topic("crime")
