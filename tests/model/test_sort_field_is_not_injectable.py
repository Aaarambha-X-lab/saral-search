"""A client-supplied sort field goes straight into Solr's `sort` parameter.

`SolrAdapter._params_for` builds the sort as

    f"{self._SORT_FIELD.get(c.module) or c.field} {c.direction}"

so for `module="static"` the lookup misses and the CLIENT'S string is
interpolated into a Solr query parameter. Until 2026-08-15 the only check on
that string was that it was non-empty.

MEASURED against the running API before the fix -- every one of these returned
HTTP 200:

    field="div(1,0)"                          a function query, evaluated per doc
    field="id desc,score"                     comma injection: an extra sort clause
    field="sum(inv_total_i,inv_total_i,...)"  per-document compute

Tenant isolation still held -- the tenant `fq` applies regardless -- and this is
not remote code execution: Solr function queries cannot run arbitrary code. The
real exposure is compute denial of service (a costly function evaluated over the
whole match set by anyone holding a search key) and sort behaviour the operator
never granted.

The fix belongs on the MODEL, not on the API schema, so that internal callers
and merchandiser rules are covered by the same rule as HTTP requests.
"""

import pytest
from pydantic import ValidationError

from csearch.model.plan import SortClause


@pytest.mark.parametrize(
    "field",
    [
        "div(1,0)",
        "sum(inv_total_i,inv_total_i)",
        "id desc,score",
        "query({!lucene v='*:*'})",
        "pos_i_42 desc",
        "field with spaces",
        "attr_s_brand;drop",
        "",
    ],
)
def test_a_sort_field_that_is_not_a_plain_field_name_is_refused(field):
    with pytest.raises(ValidationError):
        SortClause(module="static", field=field)


@pytest.mark.parametrize(
    "field",
    [
        "pos_i_42",              # category position -- the reason this matters
        "inv_total_i",
        "attr_f_weight",
        "price_grp_f_default",
        "brand_exact",
        "nterms_i",
    ],
)
def test_real_field_names_still_work(field):
    """The guard is worthless if it also blocks the fields people actually sort
    on. Category position in particular is the merchandiser-curated order."""
    assert SortClause(module="static", field=field).field == field


def test_the_computed_modules_still_need_no_field():
    """`nterms`, `exact` and `score` are computed from the query and carry no
    field. The validator must not start demanding one."""
    for module in ("nterms", "exact", "score"):
        assert SortClause(module=module).field is None
