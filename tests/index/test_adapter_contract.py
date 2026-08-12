"""The IndexAdapter Protocol is the engine boundary. If nothing enforces it,
it is a comment. These tests make it a contract."""

import inspect

from csearch.index.adapter import IndexAdapter
from csearch.index.solr import SolrAdapter


def test_solr_adapter_satisfies_the_protocol_structurally():
    assert isinstance(SolrAdapter("http://localhost:8983/solr"), IndexAdapter)


def test_solr_adapter_signatures_match_the_protocol():
    """isinstance() only checks method NAMES. This checks the actual signatures,
    which is what caught the collection-parameter drift."""
    mismatches = []
    for name in (
        "upsert", "patch", "delete", "commit",
        "build_projection", "swap_alias", "delete_alias", "query",
        "drop_collection", "delete_by_query",
    ):
        proto = inspect.signature(getattr(IndexAdapter, name))
        impl = inspect.signature(getattr(SolrAdapter, name))
        proto_params = [p for p in proto.parameters if p != "self"]
        impl_params = [p for p in impl.parameters if p != "self"]
        if proto_params != impl_params:
            mismatches.append(f"{name}: protocol{proto_params} != impl{impl_params}")
    assert not mismatches, "IndexAdapter drift:\n" + "\n".join(mismatches)
