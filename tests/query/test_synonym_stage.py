from csearch.model.context import QueryContext
from csearch.query.stages.synonyms import SynonymStage
from csearch.rules.model import SynonymSet


class _StaticStore:
    def __init__(self, sets: list[SynonymSet]) -> None:
        self._sets = sets
        self.tenants_asked: list[str] = []

    def list_active(self, tenant_id: str) -> list[SynonymSet]:
        self.tenants_asked.append(tenant_id)
        return self._sets


def _ctx(raw: str) -> QueryContext:
    ctx = QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = raw
    return ctx


def _sneakers() -> SynonymSet:
    return SynonymSet(set_id="footwear", tenant_id="acme", terms=["sneakers", "trainers"])


def test_stage_expands_the_corrected_query():
    """Explicit `+` because the default match mode is `all`. Without it, Solr
    applies mm=100% to the OR'd clauses and the expansion returns ZERO -- see
    rules/synonyms.py."""
    ctx = SynonymStage(_StaticStore([_sneakers()])).run(_ctx("trainers"))
    assert ctx.derived.expanded == "+(sneakers OR trainers)"


def test_stage_omits_explicit_operators_for_match_any():
    """mm=1 already means "one clause is enough", so `+` would over-constrain."""
    ctx = _ctx("trainers")
    ctx.input.match_mode = "any"
    out = SynonymStage(_StaticStore([_sneakers()])).run(ctx)
    assert out.derived.expanded == "(sneakers OR trainers)"


def test_stage_records_that_it_expanded():
    """An expanded query changes what MatchAll means, so it must be visible."""
    ctx = SynonymStage(_StaticStore([_sneakers()])).run(_ctx("trainers"))
    assert ctx.diag.notes.get("synonyms_expanded") is True


def test_stage_leaves_an_unmatched_query_alone_and_records_nothing():
    ctx = SynonymStage(_StaticStore([_sneakers()])).run(_ctx("leather chair"))
    assert ctx.derived.expanded is None
    assert "synonyms_expanded" not in ctx.diag.notes


def test_stage_is_tenant_scoped():
    store = _StaticStore([_sneakers()])
    SynonymStage(store).run(_ctx("trainers"))
    assert store.tenants_asked == ["acme"]


def test_stage_runs_on_the_corrected_query_not_the_raw_one():
    """ParseStage lowercases and strips accents first. Expanding the raw string
    would miss 'TRAINERS' and quietly do nothing."""
    ctx = QueryContext.new(raw="TRAINERS", tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = "trainers"
    assert SynonymStage(_StaticStore([_sneakers()])).run(ctx).derived.expanded is not None
