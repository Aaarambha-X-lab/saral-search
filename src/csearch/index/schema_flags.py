"""What Solr will ACTUALLY do with a field, as opposed to what the field entry
says.

Solr field properties are inherited from the fieldType, and `/schema/fields`
returns only the properties set on the field itself. Reading that endpoint
alone is how `tools/gen_capability_manifest.py` came to report docValues=no for
tenant_id, availability_s, brand_exact and category_paths -- every one of which
Solr's Luke handler reports as `D`, because <fieldType name="string"> sets
docValues="true" for all of them.

That wrong column was copied into the attribute-schema spec and then into a
consult brief, which called the partition key a memory bomb. The claim survived
because nothing ever asked Solr.

This module is the ONE place that knows about inheritance. The manifest tool and
SolrAdapter both import it, so they cannot disagree about whether a field is
updatable in place.
"""

from __future__ import annotations

from dataclasses import dataclass

_FLAGS = ("indexed", "stored", "docValues")


def effective(spec: dict, types: dict[str, dict], prop: str) -> bool:
    """The value Solr uses: the field's own setting if it has one, else the
    fieldType's, else False.

    `prop in spec` rather than `spec.get(prop)`, because a field that
    explicitly sets docValues=false must be able to override a fieldType that
    sets it true. Inheritance is not a ratchet.
    """
    if prop in spec:
        return bool(spec[prop])
    return bool(types.get(spec.get("type", ""), {}).get(prop, False))


@dataclass(frozen=True)
class FieldFlags:
    indexed: bool
    stored: bool
    doc_values: bool

    @property
    def in_place_updatable(self) -> bool:
        """Solr performs an in-place update only when the target field is
        docValues-only. Any other shape is a full atomic update, which
        reconstructs the whole document."""
        return self.doc_values and not self.indexed and not self.stored

    @property
    def survives_reconstruction(self) -> bool:
        """Whether an atomic update on some OTHER field can preserve this one.
        Solr rebuilds the document from the index; a field it cannot read back
        is silently dropped."""
        return self.stored or self.doc_values


def resolve_spec(name: str, fields: dict[str, dict],
                 dynamic: dict[str, dict]) -> dict | None:
    """The schema entry Solr will use for this field name.

    Dynamic fields matter here, not as an edge case: `price_grp_f_trade` and
    every `attr_*` exist ONLY as patterns. A resolver that checks concrete
    fields alone reports them unknown, and a guard that fails closed on unknown
    names then refuses the entire fast lane.
    """
    if name in fields:
        return fields[name]
    for pattern, spec in dynamic.items():
        if pattern.startswith("*") and name.endswith(pattern[1:]):
            return spec
        if pattern.endswith("*") and name.startswith(pattern[:-1]):
            return spec
    return None


def resolve_flags(spec: dict, types: dict[str, dict]) -> FieldFlags:
    indexed, stored, doc_values = (effective(spec, types, p) for p in _FLAGS)
    return FieldFlags(indexed=indexed, stored=stored, doc_values=doc_values)
