"""Topic evaluation: the metrics on fixed examples, and the reference set's shape."""

import collections

import pytest
import yaml

from sentinela import topics
from sentinela.evaluation import topics as evaluation


def test_reference_set_is_well_formed():
    sets = evaluation.load_set()
    acts, news = sets["acts"], sets["news"]
    assert len(acts) == 40 and len(news) == 30
    keys = [(i["edition"], i["match"], i.get("title")) for i in acts]
    assert len(set(keys)) == len(keys)
    for item in acts:
        assert set(item["topics"]) <= topics.KEYS
        assert item["edition"].startswith("12.5")
    slugs = [i["slug"] for i in news]
    assert len(set(slugs)) == len(slugs) and all("/" not in s for s in slugs)
    for item in news:
        assert set(item["topics"]) <= topics.KEYS


def test_a_set_without_news_still_loads(tmp_path):
    path = tmp_path / "set.yaml"
    path.write_text(yaml.safe_dump({"acts": [{"edition": "12.517", "match": "x", "topics": []}]}))
    assert evaluation.load_set(path)["news"] == []


def test_unknown_topic_in_the_news_set_is_rejected(tmp_path):
    path = tmp_path / "set.yaml"
    path.write_text(yaml.safe_dump({"news": [{"slug": "a", "topics": ["crime"]}]}))
    with pytest.raises(ValueError, match="news a: unknown topic"):
        evaluation.load_set(path)


def test_unknown_topic_in_the_set_is_rejected(tmp_path):
    path = tmp_path / "set.yaml"
    path.write_text(yaml.safe_dump({"acts": [{"edition": "12.517", "match": "x", "topics": ["sports"]}]}))
    with pytest.raises(ValueError, match="unknown topic"):
        evaluation.load_set(path)


def test_exact_match_and_per_topic_scores():
    pairs = [
        ({"health"}, {"health"}),                    # exact
        ({"health", "education"}, {"health"}),       # missed education
        (set(), {"mobility"}),                       # false mobility
        ({"education"}, None),                       # unclassified: a miss
    ]
    result = evaluation.score(pairs)
    assert result["items"] == 4
    assert result["exact_match"] == 0.25
    assert result["unclassified"] == 1
    health = result["per_topic"]["health"]
    assert (health["support"], health["precision"], health["recall"]) == (2, 1.0, 1.0)
    education = result["per_topic"]["education"]
    assert (education["support"], education["precision"], education["recall"]) == (2, None, 0.0)
    mobility = result["per_topic"]["mobility"]
    assert (mobility["support"], mobility["precision"], mobility["recall"]) == (0, 0.0, None)


def test_empty_input_has_no_score():
    result = evaluation.score([])
    assert result["exact_match"] is None and result["items"] == 0

