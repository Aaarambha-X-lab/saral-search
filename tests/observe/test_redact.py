"""Redaction of free-text queries before they are logged.

`query_log` has no user, session or IP column and a test enforces that. But the
QUERY ITSELF is free text a shopper typed, and shoppers type their own names,
their email addresses, order numbers and -- genuinely, routinely -- card numbers
into search boxes. Retention alone does not fix that: it means the data is only
exposed for 90 days.

⚠️ Every fixture here uses a RESERVED value, never real PII:
  * `example.com` is reserved by RFC 2606 for exactly this
  * `555-01xx` numbers are reserved by NANP for fiction
  * `4111 1111 1111 1111` is the universally published Visa test number
Putting real PII in a fixture to test PII redaction would be the joke that
writes itself.
"""

import pytest

from csearch.observe.redact import redact

# No marker: redaction is a pure function over strings and needs no service.


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("contact me at user@example.com", "contact me at [EMAIL]"),
        ("ORDER for jane.doe+tag@example.com now", "ORDER for [EMAIL] now"),
        ("call 555-0123", "call [PHONE]"),
        ("call +1 (555) 010-0199 today", "call [PHONE] today"),
        ("4111 1111 1111 1111", "[CARD]"),
        ("4111-1111-1111-1111", "[CARD]"),
        ("4111111111111111", "[CARD]"),
    ],
)
def test_patterns_are_redacted(raw, expected):
    assert redact(raw) == expected


def test_a_card_number_is_redacted_before_a_phone_number_can_claim_it():
    """Order matters and it is not arbitrary.

    A 16-digit card matches a permissive phone pattern too. If phone ran first
    it would eat part of the card and leave the rest in the log -- a partial
    card number is still a card number, and it would look redacted.
    """
    assert "1111" not in redact("4111111111111111")


def test_ordinary_commerce_queries_are_untouched(observations=None):
    """The cost of over-redaction is silent: a merchandiser looking at Query
    Health sees `[CARD]` where a shopper searched for a model number, and the
    query that was actually failing becomes invisible.
    """
    untouched = [
        "ceiling fan",
        "size 11 running shoes",
        "iphone 15 pro max 256gb",
        "model 4111 bracket",          # 4 digits, not a card
        "part no 5550123",             # 7 digits, not formatted as a phone
        "ventilador de techo",
        "1080p monitor 144hz",
        "3/4 inch socket",
    ]
    for q in untouched:
        assert redact(q) == q, f"over-redacted a real query: {q!r}"


def test_redaction_is_idempotent():
    """Redacting twice must not mangle the placeholders -- a retry or a
    double-wired call path must not turn [EMAIL] into [EMAIL][EMAIL]."""
    once = redact("mail user@example.com or call 555-0123")
    assert redact(once) == once


def test_empty_and_absent_input_are_safe():
    assert redact("") == ""
    assert redact(None) == ""


def test_multiple_distinct_items_in_one_query():
    out = redact("user@example.com 555-0123 4111111111111111")
    assert out == "[EMAIL] [PHONE] [CARD]"


def test_it_does_not_fire_on_twenty_six_thousand_REAL_shopper_queries(observations):
    """The discriminating test. Everything above uses fixtures I chose, and a
    redactor tuned to my own examples proves nothing about real traffic.

    `tools/judged_set_esci.json` holds 26,416 genuine Amazon search queries. A
    pattern that is too eager shows up here as a merchandiser losing visibility
    of the queries that were actually failing -- Query Health would show [CARD]
    where someone searched a model number.

    Measured 2026-08-20: 0 of 26,416 redacted. If a future pattern makes this
    fire, that pattern is wrong about real commerce traffic, not right about PII.
    """
    import json
    import pathlib

    path = pathlib.Path(__file__).parent.parent.parent / "tools" / "judged_set_esci.json"
    queries = list(json.loads(path.read_text()).keys())
    assert len(queries) > 20_000, "judged set looks truncated; see CLAUDE.md trap 0"

    touched = [q for q in queries if redact(q) != q]
    observations["scanned"] = len(queries)
    observations["redacted"] = len(touched)
    observations["examples"] = touched[:10]
    assert not touched, (
        f"over-redacted {len(touched)} of {len(queries)} real queries, e.g. {touched[:5]}"
    )


def test_query_log_redacts_on_WRITE_not_on_read(db):
    """The wiring test. A pure function nothing calls protects nothing.

    Asserts against the DATABASE, not the return value: the point is that the
    raw string never lands in the table, so a breach or a backup cannot expose
    what a shopper typed.
    """
    from sqlalchemy import text

    from csearch.observe.querylog import PostgresQueryLog, QueryRecord

    log = PostgresQueryLog(db)
    assert log.record(
        QueryRecord(
            tenant_id="acme",
            site_id="US",
            query="refund to user@example.com card 4111111111111111",
            match_mode="all_partial",
            fell_back=False,
            result_count=0,
            page_matched=None,
            latency_ms=12,
            key_id="k1",
        )
    )

    with db.connect() as conn:
        stored = conn.execute(text("SELECT query FROM query_log")).scalar_one()

    assert stored == "refund to [EMAIL] card [CARD]"
    assert "example.com" not in stored
    assert "4111" not in stored


test_query_log_redacts_on_WRITE_not_on_read = __import__("pytest").mark.live(
    test_query_log_redacts_on_WRITE_not_on_read
)
