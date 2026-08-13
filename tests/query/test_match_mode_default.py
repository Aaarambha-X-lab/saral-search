"""The default match mode is a measured decision, so it gets a test.

Measured 2026-08-12 against 4,998 real Amazon products and 191 real shopper
queries (`tools/eval_recall.py`, spec query-features §3.9):

    match_mode      zero-result queries      recall@50 (grade >= 2)
    all             133 / 191  (70%)         0.133
    all_partial       5 / 191                0.494
    any               5 / 191                0.613

`all` is edismax mm=100%, which requires every term to appear in a title. Long
natural-language queries never satisfy that, so the shipped default answered
nothing for seven queries in ten.

`all_partial` is chosen over `any` deliberately. It scores lower on recall, but
it is Oracle's recommended catalogue mode and preserves MatchAll semantics --
strict when strict works, loosened only when strict finds nothing. This product
is an Endeca migration instrument (spec §3.2.1); abandoning parity semantics to
win 0.119 of recall would trade the thing being sold for a number.

These tests pin the decision so it cannot be reverted by accident.
"""

from csearch.api.schemas import SearchRequest
from csearch.model.context import QueryInput
from csearch.model.plan import RetrievalPlan


def test_public_request_default_is_all_partial():
    assert SearchRequest(q="shoes").match_mode == "all_partial"


def test_query_input_default_is_all_partial():
    inp = QueryInput(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")
    assert inp.match_mode == "all_partial"


def test_retrieval_plan_default_stays_all():
    """The ENGINE-level plan keeps `all`, and that is not an oversight.

    RetrievalPlan is the engine contract, where `all` means exactly mm=100% and
    nothing more. RetrieveStage always sets the mode explicitly from the
    request, so this default never reaches Solr on a real search. Making the
    engine contract default to a two-pass policy would put pipeline policy
    inside a data structure that is meant to be policy-free.
    """
    assert RetrievalPlan().match_mode == "all"
