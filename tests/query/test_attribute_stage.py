
from csearch.model.context import QueryContext
from csearch.model.plan import Hit, LexicalStrategy, ResultSet, RetrievalPlan
from csearch.query.attributes import AttributeVocabulary
from csearch.query.stages.attributes import AttributeResolveStage


class _Embedder:
    def _encode(self, texts):
        import math
        out = []
        for t in texts:
            w = t.split(":")[-1].strip().lower()
            v = [0.0] * 5
            for i, ch in enumerate(w[:5]):
                v[i] = (ord(ch) % 13) + 1
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class _Adapter:
    def __init__(self, retry_total: int) -> None:
        self.plans = []
        self._retry_total = retry_total

    def query(self, plan, collection):
        self.plans.append(plan)
        hits = [Hit(doc_id="A", score=1.0)] * self._retry_total
        return ResultSet(hits=hits, total=self._retry_total)


def _ctx(total: int, raw: str = "blackish") -> QueryContext:
    ctx = QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = raw
    ctx.plan = RetrievalPlan(strategies=[LexicalStrategy(fields={"title_en": 1.0}, query=raw)])
    ctx.output.results = ResultSet(total=total)
    return ctx


VOCAB = [AttributeVocabulary(field="attr_s_color", values=["Black"])]


def _stage(retry_total: int) -> AttributeResolveStage:
    return AttributeResolveStage(_Adapter(retry_total), "c", _Embedder(), VOCAB, set())


def test_a_query_with_results_is_never_touched():
    """Reinterpreting a search that worked is how you break a working search."""
    stage = _stage(9)
    out = stage.run(_ctx(total=12))
    assert stage._adapter.plans == [] and "attribute_resolution" not in out.diag.notes


def test_a_zero_result_query_is_retried_with_the_resolved_filter():
    stage = _stage(7)
    out = stage.run(_ctx(total=0))
    assert out.output.results.total == 7
    injected = [f for f in stage._adapter.plans[0].filters if f.field == "attr_s_color"]
    assert injected and injected[0].eq == "Black"


def test_the_reinterpretation_is_recorded_in_diag():
    out = _stage(7).run(_ctx(total=0))
    note = out.diag.notes["attribute_resolution"]
    assert note and "blackish" in note[0] and "Black" in note[0]


def test_a_rescue_that_finds_nothing_leaves_the_empty_result_alone():
    """Showing an unrelated filtered set is worse than showing nothing."""
    stage = _stage(0)
    out = stage.run(_ctx(total=0))
    assert out.output.results.total == 0
    assert "attribute_resolution" not in out.diag.notes


def test_words_that_resolve_are_removed_from_the_text_query():
    """'blackish shoes' -> shoes, filtered to colour Black."""
    stage = _stage(4)
    stage.run(_ctx(total=0, raw="blackish shoes"))
    assert stage._adapter.plans[0].strategies[0].query == "shoes"


def test_no_embedder_means_no_resolution_rather_than_a_crash():
    stage = AttributeResolveStage(_Adapter(5), "c", None, VOCAB, set())
    assert stage.run(_ctx(total=0)).output.results.total == 0


def test_a_query_made_ENTIRELY_of_resolved_words_drops_the_text_clause():
    """The bug this test exists for: with "blackish" the only token resolved,
    the text query stayed "blackish" and the retry searched for that word AND
    filtered to colour Black -- still zero. The stage then gave up silently and
    the whole feature looked dead while every unit test passed.

    When nothing textual remains, the attributes ARE the query.
    """
    stage = _stage(11)
    out = stage.run(_ctx(total=0, raw="blackish"))
    plan = stage._adapter.plans[0]
    assert plan.strategies == [] or plan.strategies[0].query in ("*", "*:*"), \
        f"text clause survived with nothing to search for: {plan.strategies}"
    assert out.output.results.total == 11
