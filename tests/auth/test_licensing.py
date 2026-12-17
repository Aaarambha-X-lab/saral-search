"""Tests for Anvi Search offline cryptographic commercial license verification."""

from __future__ import annotations

import base64
import json
import pathlib
import subprocess
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from tests.evidence import spec_assertion

from csearch.api.app import app
from csearch.auth.licensing import TOKEN_PREFIX, verify_license_token


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _mint_test_keypair_and_token(
    tmp_path: pathlib.Path, claims: dict[str, str]
) -> tuple[str, str]:
    priv = tmp_path / "test_priv.pem"
    pub = tmp_path / "test_pub.pem"
    subprocess.run(
        [
            "openssl",
            "genpkey",
            "-algorithm",
            "RSA",
            "-pkeyopt",
            "rsa_keygen_bits:2048",
            "-out",
            str(priv),
        ],
        check=True,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["openssl", "rsa", "-in", str(priv), "-pubout", "-out", str(pub)],
        check=True,
        stderr=subprocess.DEVNULL,
    )
    mod_out = (
        subprocess.check_output(
            ["openssl", "rsa", "-pubin", "-in", str(pub), "-modulus", "-noout"]
        )
        .decode()
        .strip()
    )
    modulus_hex = mod_out.split("=", 1)[1].lower()

    payload_b64 = _b64url(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signing_input = f"{TOKEN_PREFIX}.{payload_b64}".encode("ascii")
    sig = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", str(priv)],
        input=signing_input,
        capture_output=True,
        check=True,
    ).stdout
    token = f"{TOKEN_PREFIX}.{payload_b64}.{_b64url(sig)}"
    return modulus_hex, token


@spec_assertion(
    requirement="LIC-1",
    assertion="Unset CSEARCH_LICENSE_KEY defaults cleanly to demo-evaluation mode",
)
def test_given_no_license_key_when_verified_then_demo_evaluation_edition_is_returned():
    att = verify_license_token(None)
    assert att.edition == "demo-evaluation"
    assert att.valid is True
    assert att.commercial_use_permitted is False
    assert att.license_id is None


@spec_assertion(
    requirement="LIC-2",
    assertion="Signed RSA-2048 commercial license verifies offline and rejects tampering or expiry",
)
def test_given_signed_commercial_token_when_verified_or_tampered_then_enforces_signature_and_expiry(
    tmp_path: pathlib.Path,
):
    mod_hex, token = _mint_test_keypair_and_token(
        tmp_path,
        {
            "edition": "commercial",
            "license_id": "LIC-2027-ACME",
            "licensee": "Acme Retail Corp",
            "expires_at": "2028-06-01T00:00:00Z",
        },
    )
    now = datetime(2027, 1, 15, tzinfo=UTC)
    valid_att = verify_license_token(token, now=now, modulus_hex=mod_hex)
    assert valid_att.edition == "commercial"
    assert valid_att.valid is True
    assert valid_att.commercial_use_permitted is True
    assert valid_att.license_id == "LIC-2027-ACME"
    assert valid_att.licensee == "Acme Retail Corp"

    # Expired check fails closed
    expired_att = verify_license_token(
        token, now=datetime(2029, 1, 1, tzinfo=UTC), modulus_hex=mod_hex
    )
    assert expired_att.valid is False
    assert expired_att.commercial_use_permitted is False
    assert expired_att.edition == "invalid-commercial-key"

    # Forged / wrong-key check against AarambhaX production public modulus fails closed
    wrong_key_att = verify_license_token(token, now=now)
    assert wrong_key_att.valid is False
    assert wrong_key_att.commercial_use_permitted is False


@spec_assertion(
    requirement="LIC-3",
    assertion="Every HTTP response and /license endpoint exposes the active license edition",
)
def test_given_api_when_license_and_seo_routes_called_then_headers_and_crawl_files_resolve():
    client = TestClient(app)
    res = client.get("/license")
    assert res.status_code == 200
    assert res.headers.get("X-Anvi-License-Mode") == "demo-evaluation"
    body = res.json()
    assert body["edition"] == "demo-evaluation"
    assert body["commercial_use_permitted"] is False
    assert client.get("/robots.txt").status_code == 200
    assert client.get("/sitemap.xml").status_code == 200
