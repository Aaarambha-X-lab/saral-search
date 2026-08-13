"""Tenancy is a security boundary, not a convenience field.

Until 2026-08-13 the tenant came from `X-Tenant-Id`, a plain header anyone could
set: past the proxy, any caller could read and write any tenant's catalogue,
rules and merchandising. It now comes from a verified credential, and there is
no input that can change it.

Every test here is about that.
"""

import pytest

pytestmark = pytest.mark.live


# --- authentication ----------------------------------------------------------


def test_no_credential_is_401_not_400(anonymous_client):
    """401, because the request is UNAUTHENTICATED. It used to be a 400 for a
    missing header, which framed a security failure as a formatting mistake."""
    assert anonymous_client.post("/search", json={"q": "x"}).status_code == 401
    assert anonymous_client.get("/rules").status_code == 401


def test_a_401_says_how_to_authenticate(anonymous_client):
    """RFC 7235. Without it a client cannot tell an auth failure from any other
    refusal."""
    response = anonymous_client.get("/rules")
    assert response.headers.get("WWW-Authenticate") == "Bearer"


@pytest.mark.parametrize(
    "header",
    [
        "Bearer garbage",
        "Bearer sk_live_deadbeefdead_" + "z" * 43,  # well-formed, unknown
        "Basic YWJjOmRlZg==",
        "sk_live_deadbeefdead_zzz",  # no scheme
    ],
)
def test_bad_credentials_are_refused(anonymous_client, header):
    r = anonymous_client.get("/rules", headers={"Authorization": header})
    assert r.status_code == 401


def test_the_401_body_never_says_WHICH_part_was_wrong(anonymous_client):
    """Distinguishing 'no such key' from 'wrong secret' is a discovery oracle:
    an attacker could enumerate valid key ids by watching the difference."""
    unknown = anonymous_client.get(
        "/rules", headers={"Authorization": "Bearer sk_live_deadbeefdead_" + "z" * 43}
    )
    missing = anonymous_client.get("/rules")
    assert unknown.json() == missing.json()


def test_the_X_TENANT_ID_header_no_longer_does_ANYTHING(anonymous_client):
    """It is deleted, not deprecated. Accepted-but-ignored would be worse than
    either: a caller would believe they had switched tenant while silently
    acting on another."""
    r = anonymous_client.get("/rules", headers={"X-Tenant-Id": "acme"})
    assert r.status_code == 401


def test_a_revoked_key_stops_working_immediately(client, services):
    """No cache, no grace period. Revocation that takes effect 'soon' is not
    revocation."""
    assert client.get("/rules").status_code == 200
    key_id = client.headers["Authorization"].split("_")[2]
    assert services.auth.revoke(key_id) is True
    assert client.get("/rules").status_code == 401


# --- tenant isolation --------------------------------------------------------


def test_the_CREDENTIAL_decides_the_tenant(client, seeded):
    body = client.post("/search", json={"q": "running"}).json()
    assert body["diag"]["tenant"] == "acme"


def test_tenant_id_in_the_body_is_still_refused_outright(client, seeded):
    """Not ignored -- REFUSED. A silently dropped tenant_id looks like it
    worked, which is how a caller ends up believing it scoped a query that was
    never scoped."""
    r = client.post("/search", json={"q": "running", "tenant_id": "victim"})
    assert r.status_code == 422


def test_a_rule_written_by_one_tenant_is_invisible_to_another(client, rival_client):
    client.put(
        "/rules/mine",
        json={
            "conditions": [{"kind": "always"}],
            "effects": [{"kind": "pin", "doc_ids": ["X"]}],
        },
    )
    assert client.get("/rules").json() != []
    assert rival_client.get("/rules").json() == []
    assert rival_client.get("/rules/mine").status_code == 404


def test_one_tenants_pin_does_not_affect_another_tenants_search(
    client, rival_client, seeded
):
    """The end-to-end version: the leak that would actually hurt."""
    baseline = client.post("/search", json={"q": "running"}).json()
    first = baseline["layout"][0]["results"][0]["doc_id"]

    rival_client.put(
        "/rules/rival-pin",
        json={
            "conditions": [{"kind": "query_is", "value": "running"}],
            "effects": [{"kind": "pin", "doc_ids": ["acme!US!S2"]}],
        },
    )

    after = client.post("/search", json={"q": "running"}).json()
    assert after["layout"][0]["results"][0]["doc_id"] == first
    assert after["diag"]["rules_fired"] == []


def test_a_synonym_is_tenant_scoped_too(client, rival_client, seeded):
    rival_client.put("/synonyms/footwear", json={"terms": ["sneakers", "shoe"]})
    body = client.post("/search", json={"q": "sneakers"}).json()
    assert body["total"] == 0, "another tenant's synonym expanded our query"


def test_pages_are_tenant_scoped(client, rival_client, db):
    client.put(
        "/pages",
        json={
            "page_type": "category",
            "nav_state": ["mens"],
            "profile": None,
            "site_id": "US",
            "status": "active",
            "zones": {},
        },
    )
    assert client.get("/pages?site_id=US").json() != []
    assert rival_client.get("/pages?site_id=US").json() == []


# --- scopes ------------------------------------------------------------------


def test_a_search_key_can_search(search_only_client, seeded):
    assert search_only_client.post("/search", json={"q": "running"}).status_code == 200


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("get", "/rules", None),
        ("put", "/rules/x", {"conditions": [{"kind": "always"}], "effects": []}),
        ("get", "/pages?site_id=US", None),
        ("put", "/synonyms/x", {"terms": ["a", "b"]}),
        ("get", "/feed/orphans", None),
    ],
)
def test_a_search_key_cannot_touch_ADMIN_endpoints(
    search_only_client, method, path, body
):
    """A storefront key lives in an application exposed to the public internet.
    It must not be able to rewrite merchandising or reindex the catalogue.

    403, not 401: the credential is genuine, the permission is not.
    """
    call = getattr(search_only_client, method)
    r = call(path, json=body) if body is not None else call(path)
    assert r.status_code == 403, f"{method.upper()} {path} was reachable"


# --- site restriction --------------------------------------------------------


def test_a_key_may_use_a_site_it_lists(us_only_client, seeded):
    assert us_only_client.post(
        "/search", json={"q": "running", "site_id": "US"}
    ).status_code == 200


def test_a_site_outside_the_key_is_403_NOT_an_empty_result(us_only_client, seeded):
    """An empty result reads as 'no products matched' and would send a customer
    to debug their catalogue instead of their credential."""
    r = us_only_client.post("/search", json={"q": "running", "site_id": "MX"})
    assert r.status_code == 403


def test_the_site_restriction_also_applies_to_writes(us_only_client, db):
    r = us_only_client.put(
        "/pages",
        json={
            "page_type": "category",
            "nav_state": ["mens"],
            "profile": None,
            "site_id": "MX",
            "status": "active",
            "zones": {},
        },
    )
    assert r.status_code == 403
