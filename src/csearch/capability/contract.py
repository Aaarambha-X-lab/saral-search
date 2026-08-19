"""A machine-readable statement of what this deployment can actually do.

Produced by EXECUTING the mapper over the reference document and asking the LIVE
schema what happened to each field. Nothing here is hand-written, which is the
entire claim: every vendor's API documentation is authored and drifts, and an
agent that composes a query from drifted documentation gets a 400 and stops
trying.

The half that matters most is `unsupported`
-------------------------------------------
An agent that knows there is no recommendations endpoint asks somewhere else. An
agent that discovers it by 404 has already wasted the shopper's turn. Saying what
is NOT here is cheaper for us and more useful to them than any feature list.

⚠️ This describes CAPABILITY, not permission. What a given caller may actually
reach is decided by their key's scopes and sites, and the facet set is decided by
the tenant's registry -- so a contract fetched by one credential is not a
contract for another.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from csearch.capability.declare import CAPABILITIES
from csearch.index.mapping import cpd_to_solr_doc
from csearch.index.schema_flags import FieldFlags, resolve_flags, resolve_spec

# Query capabilities the pipeline genuinely has, named for an agent rather than
# for us. Hard-coded because they are properties of the CODE, not of the schema,
# and each is covered by a test that fails if the capability is removed.
# Lexical is CORE and always available. The rest are capability-dependent, so the
# tuple below is only the ceiling -- `query_modes_for()` narrows it to what a given
# deployment and tenant can actually run.
QUERY_MODES = ("lexical", "semantic", "hybrid", "rerank")

# capability name -> the query modes it makes possible.
_MODES_BY_CAPABILITY = {
    "semantic": ("semantic", "hybrid"),
    "rerank": ("rerank",),
}


def query_modes_for(effective: set[str]) -> tuple[str, ...]:
    """The modes THIS caller can actually use.

    🔴 Hardcoding the full tuple was drift of exactly the kind this module's
    docstring warns about: an agent composing a hybrid query against a deployment
    with no embedder gets a 400 and stops trying. `lexical` is unconditional
    because retrieval is core.
    """
    modes = {"lexical"}
    for name in effective:
        modes.update(_MODES_BY_CAPABILITY.get(name, ()))
    return tuple(m for m in QUERY_MODES if m in modes)

# Endeca's match modes, exposed because an agent sending a long constraint-heavy
# query needs to know it can loosen. `all` demands every term appear, which long
# queries never satisfy -- measured at 133 of 191 ESCI queries returning zero.
MATCH_MODES = ("all", "all_partial", "any")

# 🔴 Stated so an agent stops asking. Each entry is a real gap, not a
# simplification, and each is named in the roadmap.
UNSUPPORTED = {
    # NOT "no recommendations endpoint" -- GET /recommend/{doc_id} exists and is
    # declared by the `recommend` capability. What is missing is the BEHAVIOURAL
    # half. Corrected 2026-08-18: the old wording was hand-written drift of exactly
    # the kind this module's docstring warns about, and it was contradicted by the
    # app's own route table.
    "behavioural_recommendations": (
        "recommendations are STRUCTURAL; behavioural ranking is blocked on "
        "behavioural capture, which is off"
    ),
    "personalization": "segment-based only; no per-shopper affinity",
    "conversational": "no generative answer layer; use these fields with your own",
    "autocomplete_terms": "suggestions are PRODUCTS, not query terms",
    "thesaurus_hierarchy": "synonyms only -- equivalent sets and one-way expansion",
    "image_search": "image_vector exists and is never populated; e5 is text-only",
}


# Solr fieldType -> the value shape an agent must send. Without this the
# contract is not sufficient to compose a query: an agent filtering a numeric
# field with a string gets a 400, which is exactly what the first version of
# this module's own test did.
_VALUE_SHAPE = {
    "string": "string", "boolean": "boolean",
    "pint": "integer", "plong": "integer",
    "pfloat": "number", "pdate": "date",
    "text_en": "text", "text_es": "text", "text_exact": "text",
}

# kNN vector fields are indexed, and NOT filterable in any useful sense: they
# answer vector similarity, not term or range matching. Advertising them as
# filterable would send an agent to a guaranteed 400.
_NOT_FILTERABLE_TYPES = frozenset({"knn_384"})


@dataclass(frozen=True)
class Contract:
    """What an agent can ask this deployment for."""

    filterable: list[str] = field(default_factory=list)
    # field -> value shape, so an agent sends the right TYPE first time.
    value_shapes: dict[str, str] = field(default_factory=dict)
    facetable: list[str] = field(default_factory=list)
    sortable: list[str] = field(default_factory=list)
    retrievable: list[str] = field(default_factory=list)
    query_modes: tuple[str, ...] = QUERY_MODES
    match_modes: tuple[str, ...] = MATCH_MODES
    unsupported: dict[str, str] = field(default_factory=lambda: dict(UNSUPPORTED))
    # The optional tier this BUILD contains, from the in-code registry. This is
    # what is DECLARED, not what is effective for the caller -- gating by
    # deployment, tenant, runtime and health arrives with capability/resolve.py.
    capabilities_declared: tuple[str, ...] = tuple(sorted(CAPABILITIES))

    @property
    def all_fields(self) -> list[str]:
        return sorted(set(self.filterable) | set(self.facetable)
                      | set(self.sortable) | set(self.retrievable))

    def as_dict(self) -> dict:
        return {
            "filterable": self.filterable,
            "value_shapes": self.value_shapes,
            "facetable": self.facetable,
            "sortable": self.sortable,
            "retrievable": self.retrievable,
            "query_modes": list(self.query_modes),
            "match_modes": list(self.match_modes),
            "unsupported": self.unsupported,
            "capabilities_declared": list(self.capabilities_declared),
        }


def emitted_field_flags(schema: dict[str, dict], dynamic: dict[str, dict],
                        types: dict[str, dict]) -> dict[str, FieldFlags]:
    """Every field the mapper emits, with the flags Solr will actually use.

    THE shared source. `tools/gen_capability_manifest.py` renders this as
    markdown for humans and `build_contract` shapes it for machines; a second
    computation would be a second description of the system.
    """
    emitted = cpd_to_solr_doc(reference_document())
    out: dict[str, FieldFlags] = {}
    for name in sorted(emitted):
        spec = resolve_spec(name, schema, dynamic)
        if spec is not None:
            out[name] = resolve_flags(spec, types)
    return out


def reference_document():
    # Imported lazily so `reference_document.py` can import model types without
    # a cycle through this module.
    from csearch.capability.reference_document import reference_cpd

    return reference_cpd()


def build_contract(schema: dict[str, dict], dynamic: dict[str, dict],
                   types: dict[str, dict],
                   facet_fields: list[str] | None = None) -> Contract:
    """Shape the flags into what an agent needs to compose a correct query.

    `facet_fields` comes from the tenant's registry when there is one. Facets are
    the one part of this that is tenant-specific, because a merchandiser decides
    them -- so a contract built without it advertises what the SCHEMA can facet
    rather than what this tenant will.
    """
    flags = emitted_field_flags(schema, dynamic, types)

    def field_type(name: str) -> str:
        spec = resolve_spec(name, schema, dynamic) or {}
        return spec.get("type", "")

    # 🔴 `indexed` is the line. A docValues-only field can be sorted and faceted
    # but NOT filtered by an index lookup -- Solr will answer, by scanning every
    # value. Advertising price_grp_f_* as filterable would send an agent down a
    # linear scan on every query and look like our fault when it is slow.
    filterable = sorted(
        n for n, f in flags.items()
        if f.indexed and field_type(n) not in _NOT_FILTERABLE_TYPES
    )
    sortable = sorted(n for n, f in flags.items() if f.doc_values)
    retrievable = sorted(n for n, f in flags.items() if f.stored)

    return Contract(
        filterable=filterable,
        value_shapes={n: _VALUE_SHAPE.get(field_type(n), "string")
                      for n in filterable},
        facetable=sorted(facet_fields) if facet_fields is not None
        else sorted(n for n, f in flags.items() if f.indexed and f.doc_values),
        sortable=sortable,
        retrievable=retrievable,
    )
