"""Gazette MCP queries: validation and SQL building without a database, and the
read-only guarantee against the local database when it is up."""

from datetime import date

import pytest

from sentinela.gazette import queries as q


class FakeConn:
    """Records statements; returns no rows."""

    def __init__(self, rows=None, one=None):
        self.rows = rows or []
        self.one = one
        self.calls: list[tuple[str, object]] = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        self.sql, self.params = sql, params
        return self

    def fetchall(self):
        if "SELECT id, topics" in getattr(self, "sql", ""):  # the topics lookup: no topics
            return [(act_id, None) for act_id in self.params[0]]
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else self.one


def test_dates_out_of_order_are_rejected():
    with pytest.raises(q.QueryError, match="must not be after"):
        q.list_acts(FakeConn(), "2026-11-13", "2026-11-09")
    with pytest.raises(q.QueryError, match="must not be after"):
        q.query_awards(FakeConn(), since="2026-11-13", until="2026-11-09")


def test_bad_date_format():
    with pytest.raises(q.QueryError, match="YYYY-MM-DD"):
        q.list_acts(FakeConn(), "10/11/2026", "2026-11-10")


def test_list_range_longer_than_31_days():
    with pytest.raises(q.QueryError, match="shorter range"):
        q.list_acts(FakeConn(), "2026-10-01", "2026-11-10")
    q.list_acts(FakeConn(one=(0,)), "2026-10-11", "2026-11-10")  # exactly 31 days


@pytest.mark.parametrize("limit,offset", [(0, 0), (201, 0), (10, -1)])
def test_limits_out_of_range(limit, offset):
    with pytest.raises(q.QueryError, match="limit|offset"):
        q.list_acts(FakeConn(), "2026-11-10", "2026-11-10", limit=limit, offset=offset)
    with pytest.raises(q.QueryError, match="limit|offset"):
        q.query_awards(FakeConn(), limit=limit, offset=offset)


def test_empty_list_counts_total():
    result = q.list_acts(FakeConn(one=(0,)), date(2026, 11, 10), date(2026, 11, 10))
    assert result.acts == [] and result.total == 0


def test_cnpj_is_normalized_whatever_the_punctuation():
    assert q.award_filters(cnpj="41.992.588/0001-94")["cnpj"] == "41992588000194"
    assert q.award_filters(cnpj=" 41992588000194 ")["cnpj"] == "41992588000194"
    with pytest.raises(q.QueryError, match="14 digits"):
        q.award_filters(cnpj="41.992.588")


def test_blank_filters_are_ignored():
    params = q.award_filters(cnpj=" ", supplier="", buyer="  ")
    assert params["cnpj"] is None and params["supplier"] is None and params["buyer"] is None


def test_unknown_group_by():
    with pytest.raises(q.QueryError, match="group_by must be one of"):
        q.query_awards(FakeConn(), group_by="cnpj")


def test_group_by_is_never_built_from_input():
    with pytest.raises(q.QueryError):
        q.group_sql("supplier; DROP TABLE awards")
    for name in ("supplier", "buyer", "tender"):
        sql = q.group_sql(name)
        assert "GROUP BY" in sql and "%(cnpj)s" in sql


def test_filters_go_as_parameters():
    conn = FakeConn()
    q.query_awards(conn, supplier="o'caminho", buyer="Educação")
    sql, params = conn.calls[0]
    assert "caminho" not in sql and "educacao" not in sql
    assert params["supplier"] == ["caminho"] and params["buyer"] == ["educacao"]


def test_a_name_filter_matches_word_by_word_without_accents_or_connectors():
    assert q.name_words("Secretaria de Educação", "buyer") == ["secretaria", "educacao"]
    assert q.name_words("  SECRETARIA   municipal da EDUCACAO ", "buyer") == ["secretaria", "municipal", "educacao"]
    assert q.name_words("   ", "buyer") is None
    with pytest.raises(q.QueryError):
        q.name_words("de da do", "buyer")


def test_the_stored_name_is_compared_without_accents():
    assert len(q._ACCENTED) == len(q._PLAIN)
    assert q.plain("SECRETARIA MUNICIPAL DA EDUCAÇÃO") == "secretaria municipal da educacao"


def test_unknown_act():
    with pytest.raises(q.QueryError, match="act 999 not found"):
        q.get_act(FakeConn(), 999)


def test_get_act_truncates_long_text():
    row = (1, "PORTARIA Nº 1", "PORTARIA", "SEC", "12.518", date(2026, 11, 10), 2, "x" * 50)
    act = q.get_act(FakeConn([row]), 1, max_chars=20)
    assert act.truncated and len(act.content) == 20
    assert act.act.citation == "PORTARIA Nº 1 — DO 12.518 de 2026-11-10, p. 2"


def _db():
    from sentinela.db import connect_read_only

    try:
        return connect_read_only()
    except Exception:
        pytest.skip("local database not running (make up)")


def test_read_only_connection_refuses_writes():
    import psycopg

    conn = _db()
    with conn:
        before = conn.execute("SELECT count(*) FROM editions").fetchone()[0]
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute(
                "INSERT INTO editions (cespro_id, number, published_on, page_count, pdf_url, pdf_path) "
                "VALUES ('ro-test', '0', '2026-01-01', 1, 'x', 'x')"
            )
        assert conn.execute("SELECT count(*) FROM editions").fetchone()[0] == before


def test_act_type_is_checked_and_lower_cased():
    assert q.check_act_type("PORTARIA") == "portaria"
    assert q.check_act_type(" ") is None
    with pytest.raises(q.QueryError, match="unknown act_type 'memorando'; use one of: .*portaria"):
        q.check_act_type("memorando")


def test_list_acts_filters_by_topic_in_the_query_and_the_count():
    conn = FakeConn(rows=[], one=(0,))
    q.list_acts(conn, date(2026, 11, 9), date(2026, 11, 13), topic="health")
    sql, params = conn.calls[0]
    assert "a.topics @> ARRAY[%(topic)s]::text[]" in sql
    assert params["topic"] == "health"


def test_list_acts_rejects_an_unknown_topic():
    with pytest.raises(q.QueryError, match="unknown topic"):
        q.list_acts(FakeConn(), date(2026, 11, 9), date(2026, 11, 13), topic="crime")
