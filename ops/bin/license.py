#!/usr/bin/env python3
"""Issue or verify offline RSA-2048 Commercial License tokens for Anvi Search.

Maintainer minting example (private key stays OUTSIDE the repository):
  .venv/bin/python ops/bin/license.py issue \
    --private-key ~/.config/anvi-licensing/aarambhax_anvi_license_signing_private.pem \
    --license-id LIC-2027-0001 \
    --licensee "Acme Retail Corp" \
    --expires-at 2028-01-01T00:00:00Z

Customer / operator verification example (100% offline, zero egress):
  .venv/bin/python ops/bin/license.py verify --token "anvi_lic_v1...."
"""

from __future__ import annotations

import argparse
import base64
import json
import pathlib
import subprocess
import sys
from datetime import UTC, datetime

from csearch.auth.licensing import TOKEN_PREFIX, verify_license_token


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def issue_token(
    private_key_path: pathlib.Path,
    *,
    license_id: str,
    licensee: str,
    expires_at: str,
) -> str:
    if not private_key_path.exists():
        raise FileNotFoundError(f"Signing key not found: {private_key_path}")
    claims = {
        "edition": "commercial",
        "issued_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "issuer": "AarambhaX Lab",
        "license_id": license_id,
        "licensee": licensee,
        "expires_at": expires_at,
    }
    payload_b64 = _b64url_encode(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signing_input = f"{TOKEN_PREFIX}.{payload_b64}".encode("ascii")
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", str(private_key_path)],
        input=signing_input,
        capture_output=True,
        check=True,
    )
    sig_b64 = _b64url_encode(proc.stdout)
    token = f"{TOKEN_PREFIX}.{payload_b64}.{sig_b64}"
    check = verify_license_token(token)
    if not check.commercial_use_permitted:
        raise RuntimeError(f"Self-verification failed after signing: {check.notice}")
    return token


def main() -> int:
    parser = argparse.ArgumentParser(description="Anvi Search offline license tool")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_issue = sub.add_parser("issue", help="Mint a signed commercial license token")
    p_issue.add_argument("--private-key", required=True, type=pathlib.Path)
    p_issue.add_argument("--license-id", required=True)
    p_issue.add_argument("--licensee", required=True)
    p_issue.add_argument("--expires-at", required=True, help="ISO-8601 UTC expiry")

    p_verify = sub.add_parser("verify", help="Verify a CSEARCH_LICENSE_KEY token")
    p_verify.add_argument("--token", required=True)

    args = parser.parse_args()
    if args.cmd == "issue":
        print(
            issue_token(
                args.private_key,
                license_id=args.license_id,
                licensee=args.licensee,
                expires_at=args.expires_at,
            )
        )
        return 0

    att = verify_license_token(args.token)
    print(json.dumps(att.as_dict(), indent=2))
    return 0 if att.valid else 1


if __name__ == "__main__":
    sys.exit(main())
