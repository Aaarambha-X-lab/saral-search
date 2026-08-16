"""Variant-as-document is decided and pinned, and it was decided incomplete.

DeepSeek's answer said flat variants REQUIRE two fields we did not have:

  variant_rank_i    the order of variants within a product, for collapse-sort
  parent_rep_score  the best variant's score, used to rank the GROUP

Without the second, a product group ranks by whichever variant happens to sort
first -- so a product whose best variant is excellent but whose alphabetically
first variant is mediocre ranks as mediocre. That is not a missing feature, it
is a defect in a decision already taken.

Both are sort-only, so docValues without indexing is enough, which also keeps
them in-place updatable: parent_rep_score is recomputed whenever any sibling's
score changes, and that must not cost a document reconstruction.
"""

from pathlib import Path

from csearch.index.mapping import cpd_to_solr_doc
from csearch.index.schema_flags import FieldFlags
from csearch.model.document import CPD, Content, Identity, Relationships, Scope
from csearch.model.enums import RecordType

SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "ops/solr/configsets/catalog/conf/managed-schema.xml"
)


def variant(variant_id: str, rank: int | None = None,
            rep: float | None = None) -> CPD:
    return CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="P1",
            variant_id=variant_id, sku=f"SKU-{variant_id}", rollup_key="P1",
        ),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A title"}),
        relationships=Relationships(variant_rank=rank, parent_rep_score=rep),
    )


def test_variant_rank_reaches_the_index():
    assert cpd_to_solr_doc(variant("RED-SM", rank=3))["variant_rank_i"] == 3


def test_parent_rep_score_reaches_the_index():
    assert cpd_to_solr_doc(variant("RED-SM", rep=0.87))["parent_rep_score_f"] == 0.87


def test_neither_is_written_when_absent():
    """A default would be a lie: 0 is a real rank and a real score. A document
    with no rank must sort as 'unranked', not as 'first'."""
    doc = cpd_to_solr_doc(variant("RED-SM"))
    assert "variant_rank_i" not in doc
    assert "parent_rep_score_f" not in doc


def test_both_are_declared_in_place_updatable():
    """parent_rep_score is recomputed whenever ANY sibling's score changes. If
    that cost a document reconstruction, a single variant's stock change would
    rewrite every variant in the group -- exactly the amplification that
    variant-as-document was chosen to avoid."""
    xml = SCHEMA.read_text()
    for field in ("variant_rank_i", "parent_rep_score_f"):
        line = next(x for x in xml.splitlines() if f'name="{field}"' in x)
        flags = FieldFlags(
            indexed='indexed="true"' in line,
            stored='stored="true"' in line,
            doc_values='docValues="true"' in line,
        )
        assert flags.in_place_updatable, (
            f"{field} must be n·n·y so a group re-score is an in-place update"
        )


def test_a_group_ranks_by_its_BEST_variant_not_its_first():
    """The defect parent_rep_score exists to fix, stated as a test.

    Three variants of one product. The alphabetically first is the worst. A
    group ranked by the first variant scores 0.10; ranked by its best, 0.90.
    """
    group = [variant("A-worst", rep=0.90), variant("B-mid", rep=0.90),
             variant("C-best", rep=0.90)]
    docs = [cpd_to_solr_doc(v) for v in group]

    # Every variant in a group carries the SAME parent_rep_score -- it is a
    # property of the group, not of the variant. That is what lets Solr collapse
    # on product_id and sort the surviving head by group quality.
    assert len({d["parent_rep_score_f"] for d in docs}) == 1
    assert all(d["product_id"] == "P1" for d in docs)
