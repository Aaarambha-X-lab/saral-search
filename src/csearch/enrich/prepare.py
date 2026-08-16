"""Lane A steps 6 to 9, over one canonical document.

    6  normalisation   attribute keys and values made canonical
    7  classification  product_type, when the model is confident
    8  policy          the registry's answer for THIS product
    9  derivation      rollup_key, dedup_key, completeness

Step 11 (policy-driven mapping) is not here: it belongs to the projection, and
this module may not import csearch.index. What it does is RETURN the policy so
the caller can hand it to the adapter.

Why an injected resolver
------------------------
`tests/test_layering.py` forbids enrich/ from importing sqlalchemy, so this
cannot hold `AttributeRegistryStore`. The composition root binds the callable,
exactly as it already does for `enrichers`. That is not a workaround: a document
transform that could reach the database would be a document transform nobody
could run offline.
"""

from __future__ import annotations

from collections.abc import Callable

from csearch.enrich.derive import completeness_score, dedup_key, rollup_key
from csearch.enrich.normalise import colour_family, normalise_key, normalise_value
from csearch.model.document import CPD, Attribute
from csearch.registry.model import AttributePolicy

PolicyResolver = Callable[[str, str | None, list[str]], AttributePolicy]

_COLOUR_KEYS = ("colour",)


class DocumentPreparer:
    def __init__(self, policy_resolver: PolicyResolver | None = None,
                 classifier=None) -> None:
        self._resolve = policy_resolver
        self._classifier = classifier

    def prepare(self, doc: CPD) -> tuple[CPD, AttributePolicy | None]:
        # Copy first. The caller may still hold the original -- reindex()
        # assembles once and could reasonably reuse it -- and a transform that
        # mutates its input makes that a bug nobody would look for.
        prepared = doc.model_copy(deep=True)

        prepared.attributes = self._normalise_attributes(prepared.attributes)
        product_type = self._classify(prepared)
        policy = self._policy(prepared, product_type)
        self._derive(prepared, policy)
        return prepared, policy

    # ---------- step 6 ----------

    def _normalise_attributes(self, attributes: list[Attribute]) -> list[Attribute]:
        out: list[Attribute] = []
        seen: set[str] = set()
        for attr in attributes:
            key = normalise_key(attr.key)
            out.append(attr.model_copy(update={
                "key": key, "value": normalise_value(attr.value),
            }))
            seen.add(key)

        # colour_family is ADDED, never substituted. A shopper filtering "navy"
        # must still find navy; the family is what a swatch facet groups by.
        for attr in list(out):
            if attr.key in _COLOUR_KEYS and attr.key + "_family" not in seen:
                family = colour_family(str(attr.value))
                if family:
                    out.append(Attribute(key=f"{attr.key}_family", value=family,
                                         facetable=True))
        return out

    # ---------- step 7 ----------

    def _classify(self, doc: CPD) -> str | None:
        if self._classifier is None:
            return None
        title = next(iter(doc.content.title.values()), "")
        text = f"{title} {doc.content.brand or ''}".strip()
        result = self._classifier.classify(text)
        if result.product_type:
            doc.meta.enrichment["product_type"] = result.product_type
            return result.product_type
        if result.runner_up:
            # The refusal is recorded WITH its numbers. "Not confident, and here
            # is how close it was" is actionable; a silent absence is not.
            doc.meta.enrichment["product_type_refused"] = (
                f"{result.runner_up}@{result.score:.3f}"
            )
        return None

    # ---------- step 8 ----------

    def _policy(self, doc: CPD, product_type: str | None) -> AttributePolicy | None:
        if self._resolve is None:
            # 🔴 None, not an empty policy. An empty one means "the registry
            # governs nothing, so project nothing", which would empty every
            # document's attributes. None means "there is no registry".
            return None
        try:
            return self._resolve(doc.scope.tenant_id, product_type,
                                 list(doc.taxonomy.category_paths))
        except Exception as exc:  # noqa: BLE001 -- a registry outage must not stop ingestion
            doc.meta.provenance["policy_error"] = str(exc)
            return None

    # ---------- step 9 ----------

    @staticmethod
    def _derive(doc: CPD, policy: AttributePolicy | None) -> None:
        axes = policy.variant_axes if policy else []
        doc.identity.rollup_key = rollup_key(doc, axes)
        doc.meta.provenance["dedup_key"] = dedup_key(doc)
        doc.derived.completeness_score = completeness_score(doc)
