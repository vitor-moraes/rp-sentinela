"""The six topics shared by the press and the city hall views (see docs/sources/README.md).

An act is labeled with zero or more of these keys. The list is the only source for the
classifier prompt, the validation of its answer and the topic evaluation.
"""

from __future__ import annotations

from typing import Literal

from dataclasses import dataclass

from sentinela.errors import QueryError

# Bump when the prompt or the topic descriptions change, so labels can be told apart.
TOPICS_VERSION = "2"


@dataclass(frozen=True, slots=True)
class Topic:
    key: str
    label: str
    description: str


TOPICS: tuple[Topic, ...] = (
    Topic(
        "health", "Health",
        "Health contracts, hiring calls for health staff, health agreements, vaccination and hospitals.",
    ),
    Topic(
        "water-sanitation", "Water & Sanitation",
        "Water and sewage: purchases and contracts for the water and sewage utility (SAERP), pipe repairs, leaks and outages.",
    ),
    Topic(
        "infrastructure-works", "Infrastructure & Works",
        "Public works and their tenders, awards and amendments: roads, green areas, lighting, buildings.",
    ),
    Topic(
        "mobility", "Mobility",
        "Transport and traffic: public transport contracts, cycle lanes, traffic decrees, RP Mobi.",
    ),
    Topic(
        "education", "Education",
        "Schools and education programs: school food, school furniture, enrollment, teaching staff programs.",
    ),
    Topic(
        "procurement-contracts", "Procurement & Contracts",
        "Tenders, awards, contracts and amendments of any kind, including purchases for other departments.",
    ),
)

KEYS: frozenset[str] = frozenset(t.key for t in TOPICS)


def validate(keys: list[str]) -> list[str]:
    """The keys in their original order without duplicates. Raises on anything outside the list."""
    unknown = [k for k in keys if k not in KEYS]
    if unknown:
        raise ValueError(f"unknown topic(s): {', '.join(unknown)}")
    return list(dict.fromkeys(keys))


# The keys as a type, so tool schemas list them as an enum and clients see the valid values.
TopicKey = Literal[tuple(t.key for t in TOPICS)]  # type: ignore[valid-type]


def check_topic(value: str | None) -> str | None:
    """A topic key, or None when no filter is asked; any other value is a QueryError."""
    if value is None:
        return None
    key = value.strip().lower()
    if key not in KEYS:
        raise QueryError(f"unknown topic {value!r}; use one of: {', '.join(t.key for t in TOPICS)}")
    return key
