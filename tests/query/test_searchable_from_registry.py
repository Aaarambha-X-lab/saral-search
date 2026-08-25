"""Which fields are searched must come from the REGISTRY, not a hardcoded dict.

🔴 This is the generator of the two bugs fixed on 2026-08-23, not a third one
beside them. `RetrieveStage` hardcodes

    fields={title_en: 3.0, brand_text: 1.5, desc_en: 0.5}

so a field becomes searchable only when a human remembers to edit that literal.
Twice they did not:

    desc_en   indexed, populated, NOT SEARCHED for a day -- +0.042 nDCG inert
    sku/mpn/gtin/product_id   indexed, populated, NEVER searched at all

And the third case is worse than either, because no audit would catch it: a
MERCHANDISER marks a custom attribute `searchable` in the registry and nothing
happens. `AttributePolicy.search_fields` already returns exactly
`{solr_field: search_weight}` for those attributes -- it is written, it is
complete, and until now nothing called it. Its sibling `facet_fields`, three
lines above it in the same class, IS wired into the query path.

⚠️ MERGED over the core defaults, never replacing them. The three text weights
are MEASURED values -- desc_en at 0.5 was worth +0.042 nDCG@10 on 5,482 human
judgements -- and a tenant with no registry must keep exactly today's behaviour.

🔴 And this carries the `mm` risk measured earlier the same day: adding fields
to `qf` changes edismax's minimum-should-match for EVERY query, which is why
identifiers are a separate branch rather than extra `qf` entries. The difference
is that this only affects a tenant who DECLARED the attributes, and it is their
declaration. `diag.notes["search_fields_source"]` names which path answered so
the effect is attributable rather than mysterious.
"""

from csearch.model.context import QueryContext
from csearch.model.plan import Hit, LexicalStrategy, ResultSet
from csearch.query.stages.retrieve import RetrieveStage

CORE = {"title_en": 3.0, "brand_text": 1.5, "desc_en": 0.5}


class _Adapter:
    def __init__(self):
        self.plans = []

    def query(self, plan, collection):
        self.plans.append(plan)
        return ResultSet(hits=[Hit(doc_id="A", score=1.0)], total=1)


def _fields(adapter) -> dict:
    lexical = next(
        s for s in adapter.plans[0].strategies if isinstance(s, LexicalStrategy)
    )
    return lexical.fields


def _run(search_fields=None):
    adapter = _Adapter()
    ctx = QueryContext.new(raw="fan", tenant_id="acme", site_id="US", locale="en-US")
    if search_fields is not None:
        ctx.input.search_fields = search_fields
    RetrieveStage(adapter, "catalog_test_v1").run(ctx)
    return adapter, ctx


def test_with_no_registry_the_core_defaults_are_UNCHANGED():
    """The regression that would matter most. A tenant who has configured
    nothing must get exactly the ranking that was measured."""
    adapter, ctx = _run(None)
    assert _fields(adapter) == CORE
    assert ctx.diag.notes.get("search_fields_source") == "core"


def test_a_registry_declared_attribute_IS_searched():
    """The merchandiser's declaration finally does something."""
    adapter, ctx = _run({"attr_t_material": 2.0})
    fields = _fields(adapter)
    assert fields["attr_t_material"] == 2.0
    assert ctx.diag.notes.get("search_fields_source") == "registry"


def test_the_registry_MERGES_over_the_core_rather_than_replacing_it():
    """Replacing would silently drop the title from the query the first time a
    tenant declared one searchable attribute -- a catastrophic, quiet failure."""
    fields = _fields(_run({"attr_t_material": 2.0})[0])
    for name, weight in CORE.items():
        assert fields[name] == weight, f"core field {name} was lost"


def test_the_registry_may_RE_WEIGHT_a_core_field():
    """A tenant whose brand matters more than ours does must be able to say so.
    Merging would be half a feature if the core always won."""
    fields = _fields(_run({"brand_text": 9.0})[0])
    assert fields["brand_text"] == 9.0
    assert fields["title_en"] == 3.0


def test_an_EMPTY_registry_declaration_is_not_the_same_as_none():
    """A tenant with a registry that marks nothing searchable gets the core --
    not an empty field list, which would return nothing for every query."""
    adapter, ctx = _run({})
    assert _fields(adapter) == CORE
    assert ctx.diag.notes.get("search_fields_source") == "core"
