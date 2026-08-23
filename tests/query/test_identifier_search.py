"""A shopper pasting a part number must find the product.

🔴 They could not, until 2026-08-23. `sku`, `product_id`, `mpn` and `gtin` are
all indexed (`type="string"`, exact match) and populated -- and the lexical
strategy queried only `title_en^3`, `brand_text^1.5`, `desc_en^0.5`. Four
identifier fields sat in the index, never searched. Proven against the live
ESCI collection:

    q=sku:1441316698                                  -> 1 hit
    the same string through the production field list -> 0 hits

This is the SECOND time this exact failure has happened here. The comment above
the field list records the first: `desc_en` was "indexed, populated and NOT
SEARCHED for a day", and the +0.042 nDCG it earned sat inert until an audit
found it.

⚠️ THE OBVIOUS FIX IS WRONG, and it was measured to be wrong before this file
was rewritten. Adding the four fields to `qf` changes edismax's `mm`
computation for EVERY query, not just identifier ones:

    "- it's not you (sara eckel)"   153 hits -> 0 hits
    nDCG@10 over 400 judged queries  0.1421 -> 0.1386

Same query, same mm, only the field COUNT changed. Every regression was a query
containing numbers.

So identifiers are a SEPARATE BRANCH that runs only when the strict pass found
nothing, and before loosening. A query that already works is never touched, so
this cannot regress ranking at all -- the property the `qf` version could not
have.
"""

from csearch.model.context import QueryContext
from csearch.model.plan import Hit, LexicalStrategy, ResultSet, RetrievalPlan
from csearch.query.stages.retrieve import RetrieveStage

IDENTIFIER_FIELDS = ("sku", "product_id", "mpn", "gtin")


class _Adapter:
    """Returns `hits` for the lexical pass, and finds an identifier only on the
    field named by `identifier_on`. Records every plan so a test can assert what
    was ASKED, not merely what came back."""

    def __init__(self, hits=(), identifier_on=None):
        self.plans: list[RetrievalPlan] = []
        self._hits = list(hits)
        self._identifier_on = identifier_on

    def query(self, plan, collection):
        self.plans.append(plan)
        fields = {f.field for f in plan.filters}
        if self._identifier_on and self._identifier_on in fields:
            return ResultSet(hits=[Hit(doc_id="IDMATCH", score=1.0)], total=1)
        if any(f in fields for f in IDENTIFIER_FIELDS):
            return ResultSet(hits=[], total=0)
        return ResultSet(hits=self._hits, total=len(self._hits))


def _run(adapter, query: str) -> QueryContext:
    ctx = QueryContext.new(raw=query, tenant_id="acme", site_id="US", locale="en-US")
    RetrieveStage(adapter, "catalog_test_v1").run(ctx)
    return ctx


def _identifier_plans(adapter) -> list[RetrievalPlan]:
    return [
        p for p in adapter.plans
        if any(f.field in IDENTIFIER_FIELDS for f in p.filters)
    ]


# ── it finds the thing ────────────────────────────────────────────────────────


def test_a_pasted_identifier_finds_the_product():
    adapter = _Adapter(hits=[], identifier_on="sku")
    ctx = _run(adapter, "1441316698")

    assert [h.doc_id for h in ctx.output.results.hits] == ["IDMATCH"]
    assert ctx.diag.notes.get("matched_identifier") is True
    assert ctx.diag.notes.get("identifier_field") == "sku"


def test_every_identifier_field_is_tried():
    """gtin is last in the order, so reaching it proves none was skipped."""
    adapter = _Adapter(hits=[], identifier_on="gtin")
    ctx = _run(adapter, "0885909950805")

    assert ctx.diag.notes.get("identifier_field") == "gtin"
    tried = [f.field for p in _identifier_plans(adapter) for f in p.filters
             if f.field in IDENTIFIER_FIELDS]
    assert tried == list(IDENTIFIER_FIELDS)


# ── and it cannot damage anything that already worked ─────────────────────────


def test_the_branch_does_NOT_run_when_the_strict_pass_found_results():
    """The property that makes this safe. The `qf` version could not have it:
    it changed matching for every query in the catalogue."""
    adapter = _Adapter(hits=[Hit(doc_id="A", score=2.0)], identifier_on="sku")
    _run(adapter, "1441316698")

    assert _identifier_plans(adapter) == [], (
        "the identifier branch ran even though the normal search had results"
    )


def test_a_MULTI_WORD_query_never_reaches_the_branch():
    """A `string` field cannot match a multi-word value, so running the lookup
    would be four pointless round trips on every zero-result prose query."""
    adapter = _Adapter(hits=[], identifier_on="sku")
    _run(adapter, "ceiling fan that does not exist")

    assert _identifier_plans(adapter) == []


def test_the_text_field_boosts_are_UNCHANGED():
    """title 3.0 / brand 1.5 / desc 0.5 are MEASURED values -- desc_en at 0.5
    was worth +0.042 nDCG@10 on 5,482 human judgements. This change must not
    disturb them."""
    adapter = _Adapter(hits=[Hit(doc_id="A", score=1.0)])
    _run(adapter, "ceiling fan")

    lexical = next(
        s for s in adapter.plans[0].strategies if isinstance(s, LexicalStrategy)
    )
    assert lexical.fields == {"title_en": 3.0, "brand_text": 1.5, "desc_en": 0.5}


def test_the_identifier_lookup_KEEPS_the_main_plans_filters():
    """🔴 An identifier lookup that dropped them would surface a product the
    tenant filter, the entitlement tokens or a merchandiser exclusion had
    removed. Search itself was found not honouring an exclusion on 2026-08-16;
    a second retrieval path is a second place for that to happen."""
    adapter = _Adapter(hits=[], identifier_on="sku")
    _run(adapter, "1441316698")

    main_filters = {f.field for f in adapter.plans[0].filters}
    assert main_filters, "the main plan carries no filters; this test cannot discriminate"

    id_plan = _identifier_plans(adapter)[0]
    carried = {f.field for f in id_plan.filters}
    assert main_filters <= carried, f"dropped {main_filters - carried}"


def test_an_identifier_lookup_that_ERRORS_does_not_fail_the_search():
    """It must degrade to the loosened pass, not to a 500."""

    class _Broken(_Adapter):
        def query(self, plan, collection):
            if any(f.field in IDENTIFIER_FIELDS for f in plan.filters):
                raise RuntimeError("solr said no")
            return super().query(plan, collection)

    ctx = _run(_Broken(hits=[]), "1441316698")
    assert "identifier_branch_error" in ctx.diag.notes
