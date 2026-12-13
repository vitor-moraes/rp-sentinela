"""Read-only queries behind the gazette MCP tools.

Plain functions over a connection, so the MCP server, the digest cron and the tests
call the same code. Every act in a result carries what is needed to cite it.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from decimal import Decimal
from typing import Literal

import psycopg
from pydantic import BaseModel

from sentinela.errors import QueryError  # re-exported: callers import it from here too
from sentinela.ingestion.acts import ACT_KEYWORDS
from sentinela.ingestion.awards import normalize_cnpj
from sentinela.topics import check_topic

MAX_ACT_CHARS = 20_000
MAX_LIST_DAYS = 31
MAX_LIMIT = 200
DEFAULT_LIMIT = 50
MAX_GROUPS = 200

ACT_TYPES = tuple(sorted({k.lower() for k in ACT_KEYWORDS} | {"other"}))

GroupBy = Literal["supplier", "buyer", "tender"]

# Fixed SQL per grouping: chosen from this map, never built from input.
_GROUPS: dict[str, tuple[str, str]] = {
    "supplier": ("aw.supplier_name, aw.cnpj", "aw.supplier_name"),
    "buyer": ("aw.buyer", "aw.buyer"),
    "tender": ("aw.modality, aw.tender_number", "concat_ws(' ', aw.modality, aw.tender_number)"),
}

PRICE_REGISTRATION_NOTE = (
    "Price registration (registro de preços) totals are maximums the city may buy up to, not amounts paid."
)


class ActRef(BaseModel):
    act_id: int
    title: str
    act_type: str
    department: str | None
    edition: str
    published_on: date
    page: int
    citation: str
    topics: list[str] | None = None  # None: not classified yet


class Act(BaseModel):
    act: ActRef
    content: str
    truncated: bool


class ActList(BaseModel):
    acts: list[ActRef]
    total: int
    limit: int
    offset: int


class AwardItem(BaseModel):
    lot: int
    item: int
    quantity: str | None
    brand: str | None
    unit_price: str | None
    total: str | None


class AwardRow(BaseModel):
    act: ActRef
    supplier_name: str
    cnpj: str
    modality: str | None
    tender_number: str | None
    process_number: str | None
    object: str | None
    buyer: str | None
    act_date: date | None
    price_registration: bool
    total: str | None
    totals_match: bool
    items: list[AwardItem]


class AwardGroup(BaseModel):
    key: str | None
    cnpj: str | None
    total: str
    awards: int
    price_registration_awards: int
    act_ids: list[int]


class AwardResult(BaseModel):
    records: list[AwardRow] | None = None
    groups: list[AwardGroup] | None = None
    total: int
    note: str = PRICE_REGISTRATION_NOTE


def citation(title: str, edition: str, published_on: date, page: int) -> str:
    """Same format as ``retrieval.Source.citation``."""
    return f"{title} — DO {edition} de {published_on}, p. {page}"


_REF_COLUMNS = "a.id, a.title, a.act_type, a.department, e.number, e.published_on, a.page_start"


def _ref(row) -> ActRef:
    act_id, title, act_type, department, edition, published_on, page = row[:7]
    return ActRef(
        act_id=act_id, title=title, act_type=act_type, department=department,
        edition=edition, published_on=published_on, page=page,
        citation=citation(title, edition, published_on, page),
    )  # fmt: skip


def coverage(conn: psycopg.Connection) -> tuple[date | None, date | None]:
    """The first and last publication dates of the editions held (None when there are none)."""
    row = conn.execute("SELECT min(published_on), max(published_on) FROM editions").fetchone()
    return row[0], row[1]


def with_topics(conn: psycopg.Connection, refs: list[ActRef]) -> list[ActRef]:
    """The same references with their stored topics (one query for all of them)."""
    if not refs:
        return []
    found = dict(conn.execute(
        "SELECT id, topics FROM acts WHERE id = ANY(%s)", ([r.act_id for r in refs],)
    ).fetchall())  # fmt: skip
    return [r.model_copy(update={"topics": found.get(r.act_id)}) for r in refs]


def _money(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


def _plain(value: Decimal | None) -> str | None:
    return None if value is None else format(value.normalize(), "f")


def parse_date(value: date | str | None, name: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise QueryError(f"{name} must be a date as YYYY-MM-DD, got {value!r}") from None


def check_range(since: date | None, until: date | None) -> None:
    if since and until and since > until:
        raise QueryError(f"since ({since}) must not be after until ({until})")


def check_limit(limit: int, offset: int = 0) -> None:
    if not 1 <= limit <= MAX_LIMIT:
        raise QueryError(f"limit must be between 1 and {MAX_LIMIT}, got {limit}")
    if offset < 0:
        raise QueryError(f"offset must not be negative, got {offset}")


def check_text(value: str | None, name: str, max_len: int = 200) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if len(value) > max_len:
        raise QueryError(f"{name} is too long (at most {max_len} characters)")
    return value


# Accented letters and their plain forms, for matching names without the unaccent extension.
_ACCENTED = "áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ"
_PLAIN = "aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC"
# Connectors left out of a name search, so "Secretaria de Educação" matches "SECRETARIA MUNICIPAL DA EDUCAÇÃO".
_CONNECTORS = frozenset({"a", "o", "e", "de", "da", "do", "das", "dos", "na", "no"})


def plain(text: str) -> str:
    """Lower case, without accents: the form both sides of a name search are compared in."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def name_words(value: str | None, name: str) -> list[str] | None:
    """The words of a name filter, plain, without connectors; each must appear in the stored name."""
    value = check_text(value, name)
    if value is None:
        return None
    words = [w for w in re.split(r"[^a-z0-9]+", plain(value)) if w and w not in _CONNECTORS]
    if not words:
        raise QueryError(f"{name} has no word to search for")
    return words


def check_act_type(value: str | None) -> str | None:
    """The stored form of an act type (lower case), or an error listing the valid ones."""
    value = check_text(value, "act_type", 40)
    if value is None:
        return None
    if value.lower() not in ACT_TYPES:
        raise QueryError(f"unknown act_type {value!r}; use one of: {', '.join(ACT_TYPES)}")
    return value.lower()


def get_act(conn: psycopg.Connection, act_id: int, max_chars: int = MAX_ACT_CHARS) -> Act:
    row = conn.execute(
        f"SELECT {_REF_COLUMNS}, a.content FROM acts a "
        "JOIN editions e ON e.cespro_id = a.edition_id WHERE a.id = %s",
        (act_id,),
    ).fetchone()
    if row is None:
        raise QueryError(f"act {act_id} not found")
    content = row[7]
    ref = with_topics(conn, [_ref(row)])[0]
    return Act(act=ref, content=content[:max_chars], truncated=len(content) > max_chars)


def list_acts(
    conn: psycopg.Connection,
    since: date | str,
    until: date | str,
    *,
    act_type: str | None = None,
    department: str | None = None,
    topic: str | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> ActList:
    since, until = parse_date(since, "since"), parse_date(until, "until")
    if since is None or until is None:
        raise QueryError("since and until are required")
    check_range(since, until)
    if (until - since).days + 1 > MAX_LIST_DAYS:
        raise QueryError(f"the range is longer than {MAX_LIST_DAYS} days; ask for a shorter range")
    check_limit(limit, offset)
    params = {
        "since": since, "until": until, "limit": limit, "offset": offset,
        "act_type": check_act_type(act_type),
        "department": check_text(department, "department"),
        "topic": check_topic(topic),
    }  # fmt: skip
    where = """
        e.published_on BETWEEN %(since)s AND %(until)s
        AND (%(act_type)s::text IS NULL OR a.act_type = %(act_type)s)
        AND (%(department)s::text IS NULL OR a.department ILIKE '%%' || %(department)s || '%%')
        AND (%(topic)s::text IS NULL OR a.topics @> ARRAY[%(topic)s]::text[])
    """
    rows = conn.execute(
        f"SELECT {_REF_COLUMNS}, count(*) OVER () FROM acts a "
        f"JOIN editions e ON e.cespro_id = a.edition_id WHERE {where} "
        "ORDER BY e.published_on, e.number, a.seq LIMIT %(limit)s OFFSET %(offset)s",
        params,
    ).fetchall()
    if rows:
        total = int(rows[0][7])
    else:
        total = int(conn.execute(
            f"SELECT count(*) FROM acts a JOIN editions e ON e.cespro_id = a.edition_id WHERE {where}",
            params,
        ).fetchone()[0])  # fmt: skip
    return ActList(acts=with_topics(conn, [_ref(r) for r in rows]), total=total, limit=limit, offset=offset)


def award_filters(
    cnpj: str | None = None,
    supplier: str | None = None,
    buyer: str | None = None,
    tender_number: str | None = None,
    since: date | str | None = None,
    until: date | str | None = None,
) -> dict:
    """Validated query parameters for ``query_awards``."""
    digits = None
    if cnpj is not None and cnpj.strip():
        digits = normalize_cnpj(cnpj)
        if digits is None:
            raise QueryError(f"cnpj must have 14 digits, got {cnpj!r}")
    since, until = parse_date(since, "since"), parse_date(until, "until")
    check_range(since, until)
    return {
        "cnpj": digits,
        "supplier": name_words(supplier, "supplier"),
        "buyer": name_words(buyer, "buyer"),
        "tender_number": check_text(tender_number, "tender_number", 40),
        "since": since,
        "until": until,
    }


def _all_words(column: str, param: str) -> str:
    """True when every word in ``param`` appears in ``column``, ignoring case and accents."""
    stored = f"lower(translate({column}, '{_ACCENTED}', '{_PLAIN}'))"
    return (
        f"(%({param})s::text[] IS NULL OR NOT EXISTS ("
        f"SELECT 1 FROM unnest(%({param})s::text[]) AS w WHERE {stored} NOT LIKE '%%' || w || '%%'))"
    )


_AWARD_WHERE = f"""
    (%(cnpj)s::text IS NULL OR aw.cnpj = %(cnpj)s)
    AND {_all_words("aw.supplier_name", "supplier")}
    AND {_all_words("aw.buyer", "buyer")}
    AND (%(tender_number)s::text IS NULL OR aw.tender_number = %(tender_number)s)
    AND (%(since)s::date IS NULL OR e.published_on >= %(since)s)
    AND (%(until)s::date IS NULL OR e.published_on <= %(until)s)
"""
_AWARD_FROM = (
    "FROM awards aw JOIN acts a ON a.id = aw.act_id JOIN editions e ON e.cespro_id = a.edition_id"
)


def group_sql(group_by: str) -> str:
    """The grouping query for one of the fixed ``_GROUPS``."""
    if group_by not in _GROUPS:
        raise QueryError(f"group_by must be one of {', '.join(_GROUPS)}, got {group_by!r}")
    columns, key = _GROUPS[group_by]
    cnpj = "aw.cnpj" if group_by == "supplier" else "NULL"
    return (
        f"SELECT {key}, {cnpj}, coalesce(sum(aw.total), 0), count(*), "
        "count(*) FILTER (WHERE aw.price_registration), array_agg(DISTINCT aw.act_id) "
        f"{_AWARD_FROM} WHERE {_AWARD_WHERE} GROUP BY {columns} "
        f"ORDER BY 3 DESC, 1 LIMIT {MAX_GROUPS}"
    )


def query_awards(
    conn: psycopg.Connection,
    *,
    cnpj: str | None = None,
    supplier: str | None = None,
    buyer: str | None = None,
    tender_number: str | None = None,
    since: date | str | None = None,
    until: date | str | None = None,
    group_by: str | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> AwardResult:
    params = award_filters(cnpj, supplier, buyer, tender_number, since, until)
    if group_by:
        rows = conn.execute(group_sql(group_by), params).fetchall()
        groups = [
            AwardGroup(
                key=r[0], cnpj=r[1], total=_money(r[2]), awards=int(r[3]),
                price_registration_awards=int(r[4]), act_ids=sorted(r[5]),
            )  # fmt: skip
            for r in rows
        ]
        return AwardResult(groups=groups, total=len(groups))

    check_limit(limit, offset)
    rows = conn.execute(
        f"SELECT {_REF_COLUMNS}, aw.id, aw.supplier_name, aw.cnpj, aw.modality, aw.tender_number, "
        "aw.process_number, aw.object, aw.buyer, aw.act_date, aw.price_registration, aw.total, "
        f"aw.totals_match, count(*) OVER () {_AWARD_FROM} WHERE {_AWARD_WHERE} "
        "ORDER BY e.published_on, a.seq, aw.seq LIMIT %(limit)s OFFSET %(offset)s",
        {**params, "limit": limit, "offset": offset},
    ).fetchall()
    items: dict[int, list[AwardItem]] = {}
    if rows:
        for award_id, lot, item, quantity, brand, unit_price, total in conn.execute(
            "SELECT award_id, lot, item, quantity, brand, unit_price, total FROM award_items "
            "WHERE award_id = ANY(%s) ORDER BY award_id, seq",
            ([r[7] for r in rows],),
        ).fetchall():
            items.setdefault(award_id, []).append(
                AwardItem(
                    lot=lot, item=item, quantity=_plain(quantity), brand=brand,
                    unit_price=_plain(unit_price), total=_money(total),
                )  # fmt: skip
            )
    records = [
        AwardRow(
            act=_ref(r), supplier_name=r[8], cnpj=r[9], modality=r[10], tender_number=r[11],
            process_number=r[12], object=r[13], buyer=r[14], act_date=r[15],
            price_registration=r[16], total=_money(r[17]), totals_match=r[18],
            items=items.get(r[7], []),
        )  # fmt: skip
        for r in rows
    ]
    labeled = with_topics(conn, [r.act for r in records])
    records = [r.model_copy(update={"act": a}) for r, a in zip(records, labeled)]
    return AwardResult(records=records, total=int(rows[0][19]) if rows else 0)
