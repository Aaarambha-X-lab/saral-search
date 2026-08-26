"""Every identifier a customer can FEED must reach the index.

🔴 The bug class this repo keeps paying for, caught a third and fourth time.
The CPD's `Identity` carries eight identifiers; `index/mapping.py` projected
three. So `mpn`, `upc` and `legacy_id` were accepted by the feed, stored in
Postgres, and silently never indexed -- a customer would send them, get a 202,
and find them unsearchable with nothing anywhere reporting a problem.

It compounds: `identifiers` (the copyField behind identifier search) lists mpn
and upc among its sources, so two of its five sources were永 empty.

`legacy_id` matters most of the four. Anvi is an ENDECA MIGRATION INSTRUMENT --
a retailer moving across has years of legacy identifiers in emails, invoices and
call-centre scripts, and "search the old id" is exactly the continuity that
makes a migration survivable.

⚠️ This test is deliberately about IDENTITY, not about every CPD leaf. Plenty of
the model is intentionally not projected -- `derived`, `meta`, provenance. A test
that demanded everything reach Solr would be noise, and noise gets exempted.
"""

import pathlib
import re

from csearch.model.document import Identity

MAPPING = pathlib.Path(__file__).parent.parent.parent / "src" / "csearch" / "index" / "mapping.py"
SCHEMA = (
    pathlib.Path(__file__).parent.parent.parent
    / "ops" / "solr" / "configsets" / "catalog" / "conf" / "managed-schema.xml"
)

# Not projected, each for a stated reason.
#
# ⚠️ Deliberately tiny, and it shrank once the test became behavioural: it
# originally excused `variant_id` and `rollup_key` too, on reasoning that turned
# out to be wrong -- the mapper DOES emit both. An exemption nobody re-checks is
# how a real gap hides, so each entry here has to survive being questioned.
NOT_PROJECTED = {
    # An enum consumed as `record_type` on the document rather than as an
    # identifier; the probe below cannot set it to a string.
    "record_type",
}


def _projected() -> set[str]:
    """What the mapper ACTUALLY emits, from running it.

    ⚠️ This read the mapper's SOURCE TEXT first, matching `"field": doc.identity.`
    with a regex. It went blind the moment the same projection was rewritten as a
    loop over `getattr` -- the behaviour was correct and the test failed, which is
    the polite version of the failure mode. The rude version is a regex that keeps
    matching after the code stops doing the thing.

    Running the mapper cannot be fooled by a refactor.
    """
    from csearch.capability.reference_document import reference_cpd
    from csearch.index.mapping import cpd_to_solr_doc

    doc = reference_cpd()
    for name in Identity.model_fields:
        if name in ("record_type",):
            continue
        # A distinctive value per field, so a mapper that writes the wrong one
        # into the wrong key is caught rather than passing on coincidence.
        setattr(doc.identity, name, f"PROBE-{name}")

    emitted = cpd_to_solr_doc(doc)
    values = {str(v) for v in emitted.values()}
    return {
        name for name in Identity.model_fields
        if f"PROBE-{name}" in values
    }


def test_every_identity_field_is_projected_or_explicitly_excused():
    """A field a customer can send and we silently drop is worse than one we
    reject: the 202 says it worked."""
    expected = set(Identity.model_fields) - NOT_PROJECTED
    missing = sorted(expected - _projected())
    assert not missing, (
        f"the feed accepts these and the index never sees them: {missing}. "
        f"Either project them, or add them to NOT_PROJECTED with the reason."
    )


def test_every_projected_identifier_exists_in_the_schema():
    """Projecting into a field Solr does not declare either errors or lands in
    a dynamic field with the wrong type, and neither is visible from here."""
    from csearch.capability.reference_document import reference_cpd
    from csearch.index.mapping import cpd_to_solr_doc

    declared = set(re.findall(r'<field name="([a-z0-9_]+)"', SCHEMA.read_text()))
    dynamic = re.findall(r'<dynamicField name="([a-z0-9_*]+)"', SCHEMA.read_text())

    def covered(key: str) -> bool:
        return key in declared or any(
            (d.startswith("*") and key.endswith(d[1:]))
            or (d.endswith("*") and key.startswith(d[:-1]))
            for d in dynamic
        )

    emitted = set(cpd_to_solr_doc(reference_cpd()))
    missing = sorted(k for k in emitted if not covered(k) and k != "id")
    assert not missing, f"projected but not declared in managed-schema.xml: {missing}"


def test_the_identifiers_copyField_has_no_DEAD_sources():
    """🔴 The failure that hid inside the fix for the last failure.

    `identifiers` is the single field identifier search queries. Every source
    it copies from must actually be populated by the mapper -- a source that is
    always empty is a silent hole in the feature, and identifier search would
    simply not find products whose only identifier is an mpn.
    """
    sources = set(
        re.findall(r'<copyField source="([a-z0-9_]+)"\s+dest="identifiers"', SCHEMA.read_text())
    )
    assert sources, "no copyField feeds `identifiers`"

    dead = sorted(sources - _projected())
    assert not dead, (
        f"`identifiers` copies from fields the mapper never writes: {dead}. "
        f"Identifier search silently cannot find products identified only by those."
    )
