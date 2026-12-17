"""Offline cryptographic commercial license verification for Anvi Search (`csearch`).

Design invariants:
  1. ZERO PHONE-HOME / ZERO EGRESS: Verification uses RSA-2048 RSASSA-PKCS1-v1_5
     SHA-256 against AarambhaX Lab's public modulus using pure Python stdlib
     (`int.from_bytes`, `pow`, `hashlib.sha256`, `hmac.compare_digest`). No outbound
     network request is ever made, preserving Anvi's strict In-VPC Zero-Egress
     privacy guarantee.
  2. DEMO / EVALUATION DEFAULT: When `CSEARCH_LICENSE_KEY` is unset, Anvi operates
     in `demo-evaluation` edition so anyone cloning the public repository can run
     demos, evaluations, and benchmarks immediately while every response and
     runtime attestation explicitly identifies the installation as non-commercial
     evaluation mode.
  3. FAIL-CLOSED ON TAMPERED OR EXPIRED COMMERCIAL KEYS: If `CSEARCH_LICENSE_KEY`
     is supplied with a forged signature, malformed payload, or expired date,
     verification fails closed (`valid=False`) and never silently grants
     `commercial` edition status.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

EditionMode = Literal["demo-evaluation", "commercial", "invalid-commercial-key"]

TOKEN_PREFIX = "anvi_lic_v1"

# AarambhaX Lab RSA-2048 Commercial License Public Key (e = 65537).
# Only the private key (held offline by AarambhaX Lab) can mint valid signatures;
# anyone with the public repository can verify a token, nobody can forge one.
AARAMBHAX_LICENSE_RSA_E = 65537
AARAMBHAX_LICENSE_RSA_N_HEX = (
    "c05ead3d7e77f6888cf7da46c9816674c4dc002434fa39a51ffb8d81a616b7e3"
    "2b9dc30f768aacea3896ed9b9b400bcd07484386cfab2c18538f9cc8be5f1488"
    "69482c0fe01307de12be20468c72c36d474f681d1dd333652c32608da5932647"
    "31821f681b4a11595a989412298503786150a2457af38158249e3a219984f4d2"
    "cbd0b652a89d81c1ff427bb7102ee738ba0178fc92ce3ff1c3d87a242eb30cdb"
    "dd47ebd0d133973aa17f1571cb99e4160839289135b5665b95549c3738039b9a"
    "32733b9af460cd192544bd89be183e973506442d53deab9eaea138483a72758f"
    "d88ada42b41d48a618822215713fa05a12b3027f08afa1773ea61321ca810bc7"
)

# ASN.1 DER DigestInfo prefix for SHA-256 per RFC 8017 §9.2.
_SHA256_DER_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


@dataclass(frozen=True)
class LicenseAttestation:
    """Immutable runtime license status exposed on headers, /health, and /architecture."""

    edition: EditionMode
    valid: bool
    commercial_use_permitted: bool
    license_id: str | None
    licensee: str | None
    expires_at: str | None
    notice: str

    def as_dict(self) -> dict[str, object]:
        return {
            "edition": self.edition,
            "valid": self.valid,
            "commercial_use_permitted": self.commercial_use_permitted,
            "license_id": self.license_id,
            "licensee": self.licensee,
            "expires_at": self.expires_at,
            "notice": self.notice,
        }


def _b64url_decode(segment: str) -> bytes:
    padded = segment + "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _verify_rs256(
    message: bytes,
    signature: bytes,
    modulus_hex: str = AARAMBHAX_LICENSE_RSA_N_HEX,
    exponent: int = AARAMBHAX_LICENSE_RSA_E,
) -> bool:
    """Pure-stdlib RFC 8017 RSASSA-PKCS1-v1_5 SHA-256 signature verification."""
    modulus = int(modulus_hex, 16)
    key_len = (modulus.bit_length() + 7) // 8
    if len(signature) != key_len:
        return False
    sig_int = int.from_bytes(signature, byteorder="big")
    if sig_int <= 0 or sig_int >= modulus:
        return False
    em = pow(sig_int, exponent, modulus).to_bytes(key_len, byteorder="big")
    digest = hashlib.sha256(message).digest()
    t_bytes = _SHA256_DER_PREFIX + digest
    ps_len = key_len - len(t_bytes) - 3
    if ps_len < 8:
        return False
    expected_em = b"\x00\x01" + (b"\xff" * ps_len) + b"\x00" + t_bytes
    return hmac.compare_digest(em, expected_em)


def verify_license_token(
    raw_token: str | None,
    *,
    now: datetime | None = None,
    modulus_hex: str = AARAMBHAX_LICENSE_RSA_N_HEX,
) -> LicenseAttestation:
    """Verify `CSEARCH_LICENSE_KEY` offline without any outbound network call."""
    cleaned = (raw_token or "").strip()
    if not cleaned:
        return LicenseAttestation(
            edition="demo-evaluation",
            valid=True,
            commercial_use_permitted=False,
            license_id=None,
            licensee=None,
            expires_at=None,
            notice=(
                "Demo & Evaluation Edition — commercial or production use requires "
                "a signed Commercial License from AarambhaX Lab."
            ),
        )

    parts = cleaned.split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        return LicenseAttestation(
            edition="invalid-commercial-key",
            valid=False,
            commercial_use_permitted=False,
            license_id=None,
            licensee=None,
            expires_at=None,
            notice="Invalid CSEARCH_LICENSE_KEY format; commercial use is not authorized.",
        )

    _, payload_b64, sig_b64 = parts
    try:
        payload_bytes = _b64url_decode(payload_b64)
        signature_bytes = _b64url_decode(sig_b64)
    except (ValueError, UnicodeEncodeError):
        return LicenseAttestation(
            edition="invalid-commercial-key",
            valid=False,
            commercial_use_permitted=False,
            license_id=None,
            licensee=None,
            expires_at=None,
            notice="Malformed base64url encoding in CSEARCH_LICENSE_KEY.",
        )

    signed_input = f"{TOKEN_PREFIX}.{payload_b64}".encode("ascii")
    if not _verify_rs256(signed_input, signature_bytes, modulus_hex=modulus_hex):
        return LicenseAttestation(
            edition="invalid-commercial-key",
            valid=False,
            commercial_use_permitted=False,
            license_id=None,
            licensee=None,
            expires_at=None,
            notice="Cryptographic signature check failed on CSEARCH_LICENSE_KEY.",
        )

    try:
        claims = json.loads(payload_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return LicenseAttestation(
            edition="invalid-commercial-key",
            valid=False,
            commercial_use_permitted=False,
            license_id=None,
            licensee=None,
            expires_at=None,
            notice="Invalid JSON claims inside signed CSEARCH_LICENSE_KEY.",
        )

    license_id = str(claims.get("license_id") or "").strip()
    licensee = str(claims.get("licensee") or "").strip()
    expires_raw = str(claims.get("expires_at") or "").strip()
    edition_claim = str(claims.get("edition") or "").strip()
    if not license_id or not licensee or not expires_raw or edition_claim != "commercial":
        return LicenseAttestation(
            edition="invalid-commercial-key",
            valid=False,
            commercial_use_permitted=False,
            license_id=license_id or None,
            licensee=licensee or None,
            expires_at=expires_raw or None,
            notice="Missing required commercial claims in CSEARCH_LICENSE_KEY.",
        )

    try:
        exp_dt = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=UTC)
    except ValueError:
        return LicenseAttestation(
            edition="invalid-commercial-key",
            valid=False,
            commercial_use_permitted=False,
            license_id=license_id,
            licensee=licensee,
            expires_at=expires_raw,
            notice="Unparseable expires_at timestamp in CSEARCH_LICENSE_KEY.",
        )

    ref_now = now or datetime.now(UTC)
    if ref_now >= exp_dt:
        return LicenseAttestation(
            edition="invalid-commercial-key",
            valid=False,
            commercial_use_permitted=False,
            license_id=license_id,
            licensee=licensee,
            expires_at=expires_raw,
            notice=f"Commercial license {license_id} expired at {expires_raw}.",
        )

    return LicenseAttestation(
        edition="commercial",
        valid=True,
        commercial_use_permitted=True,
        license_id=license_id,
        licensee=licensee,
        expires_at=expires_raw,
        notice=f"Licensed Commercial Edition issued to {licensee} ({license_id}).",
    )
