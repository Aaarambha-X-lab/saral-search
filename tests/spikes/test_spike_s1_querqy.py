"""SPIKE S1: does Querqy have a build for Solr 9.10.1?

Architecture-determining. Querqy is the merchandising rule engine in the design
(synonyms, boosts, pins, filters authored by merchandisers). It is a Java plugin
JAR coupled to a Solr version. If no compatible build exists, spec assumption A4
("Solr 9.10.1, not 10, because Querqy is version-coupled") is wrong and the rules
layer must be redesigned.

FAILURE HERE IS A FINDING, NOT A DEFECT.
"""

import httpx
import pytest

pytestmark = [pytest.mark.spike, pytest.mark.live]


def test_querqy_queryparser_is_registered(solr_url):
    """Passes only once the Querqy JAR is installed and solrconfig declares the parser."""
    r = httpx.get(
        f"{solr_url}/catalog_test_v1/select",
        params={"q": "shoe", "defType": "querqy", "rows": 0},
        timeout=15.0,
    )
    assert r.status_code == 200, (
        f"querqy parser not available: HTTP {r.status_code} — {r.text[:400]}"
    )
