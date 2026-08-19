"""🔴 One attribute must not split across two Solr fields.

`_attr_field` types an attribute by the Python value of THAT document:

    doc1: size = 10      -> attr_i_size
    doc2: size = "10.5"  -> attr_s_size

The facet then shows half the catalogue, a range filter matches half the documents,
and NOTHING errors. On a 400k push that corrupts quietly.

⚠️ Scope, measured: this can only happen on the value-type FALLBACK path. When a
registry policy exists, `definition.solr_field` is stable per attribute by
construction. `attributes_projected_by` already records which path ran.
"""

from tests.evidence import spec_assertion

from csearch.index.mapping import resolve_attribute_types


@spec_assertion(
    requirement="R33",
    assertion="the same attribute seen as int then string keeps ONE field",
)
def test_first_seen_type_wins(observations):
    known, conflicts = resolve_attribute_types(
        [{"size": 10}, {"size": "10.5"}], known={}
    )
    observations["known"] = known
    observations["conflicts"] = [c._asdict() if hasattr(c, "_asdict") else vars(c)
                                 for c in conflicts]
    assert known == {"size": "attr_i_"}
    assert len(conflicts) == 1
    assert conflicts[0].key == "size"
    assert conflicts[0].kept == "attr_i_"
    assert conflicts[0].saw == "attr_s_"


@spec_assertion(
    requirement="R33",
    assertion="a consistent attribute produces NO conflict",
)
def test_consistent_types_are_silent():
    """Without this the detector could be flagging everything and the test above
    would still pass -- trap #9."""
    known, conflicts = resolve_attribute_types(
        [{"size": 10}, {"size": 12}, {"size": 14}], known={}
    )
    assert known == {"size": "attr_i_"}
    assert conflicts == []


@spec_assertion(
    requirement="R33",
    assertion="a previously recorded type wins over the first value in THIS batch",
)
def test_the_ledger_survives_across_batches():
    """The conflict is cross-DOCUMENT, and documents arrive in batches. A detector
    that only looked within one batch would miss every conflict that spans two."""
    known, conflicts = resolve_attribute_types(
        [{"size": "10.5"}], known={"size": "attr_i_"}
    )
    assert known == {"size": "attr_i_"}
    assert len(conflicts) == 1


@spec_assertion(
    requirement="R33", assertion="bool is not treated as int"
)
def test_bool_is_distinguished_from_int():
    """`isinstance(True, int)` is True in Python, so an ordering mistake in the
    type ladder silently files every boolean under attr_i_."""
    known, _ = resolve_attribute_types([{"boxed": True}], known={})
    assert known == {"boxed": "attr_b_"}


@spec_assertion(
    requirement="R33",
    assertion="distinct attributes do not interfere with one another",
)
def test_multiple_attributes():
    known, conflicts = resolve_attribute_types(
        [{"size": 10, "colour": "red"}, {"size": "L", "colour": "blue"}], known={}
    )
    assert known == {"size": "attr_i_", "colour": "attr_s_"}
    assert [c.key for c in conflicts] == ["size"]


@spec_assertion(
    requirement="R33",
    assertion="a conflict is reported ONCE per key, not once per document",
)
def test_a_repeated_conflict_is_reported_once():
    """A 400k push with one bad attribute would otherwise produce 400k conflict
    rows, which is a second outage rather than a report."""
    _, conflicts = resolve_attribute_types(
        [{"size": "a"}, {"size": "b"}, {"size": "c"}], known={"size": "attr_i_"}
    )
    assert len(conflicts) == 1
