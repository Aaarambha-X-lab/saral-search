#!/usr/bin/env python
"""Mint, list and revoke API keys.

    ./ops/bin/apikey.py issue  acme --scopes search --label "acme storefront prod"
    ./ops/bin/apikey.py issue  acme --scopes search admin --sites US MX --expires-days 90
    ./ops/bin/apikey.py list   acme
    ./ops/bin/apikey.py revoke <key_id>

The plaintext is printed EXACTLY ONCE, at creation, and cannot be recovered:
only its hash is stored. A system that can re-display a key is one where
database access yields every key.

Reads CSEARCH_DSN, so `set -a; . ./.env; set +a` first on a deployment.
"""

import argparse
import os
import sys
from datetime import UTC, datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from sqlalchemy import create_engine  # noqa: E402

from csearch.audit.log import PostgresAuditLog  # noqa: E402
from csearch.audit.model import Actor  # noqa: E402
from csearch.auth.model import Scope  # noqa: E402
from csearch.auth.service import AuthService  # noqa: E402
from csearch.auth.store import PostgresApiKeyStore  # noqa: E402


def _engine():
    dsn = os.environ.get("CSEARCH_DSN", "postgresql+psycopg://localhost/csearch_test")
    return create_engine(dsn, future=True)


def _service() -> AuthService:
    engine = _engine()
    return AuthService(PostgresApiKeyStore(engine, audit=PostgresAuditLog(engine)))


def _operator() -> Actor:
    """Who ran this command.

    The shell's user, so a key minted from the box is attributable to a person
    rather than to "the CLI". Falls back to a named system actor -- never to
    nothing, because an unattributed grant of access is the entry an audit most
    needs.
    """
    who = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
    return Actor.workbench(who) if who else Actor.system("apikey-cli")


def _issue(args) -> int:
    expires_at = (
        datetime.now(UTC) + timedelta(days=args.expires_days)
        if args.expires_days
        else None
    )
    key, secret = _service().issue(
        actor=_operator(),
        tenant_id=args.tenant,
        scopes=[Scope(s) for s in args.scopes],
        sites=args.sites,
        label=args.label,
        expires_at=expires_at,
    )
    print(f"key_id  : {key.key_id}")
    print(f"tenant  : {key.tenant_id}")
    print(f"scopes  : {', '.join(s.value for s in key.scopes)}")
    print(f"sites   : {', '.join(key.sites) or 'ALL'}")
    print(f"expires : {key.expires_at or 'never'}")
    print()
    print("  " + secret)
    print()
    print("^ Shown ONCE. Store it in the caller's secret manager now; it cannot")
    print("  be recovered. If it leaks, revoke and issue a new one -- rotating is")
    print("  cheap, and a key nobody can revoke is not.")
    return 0


def _list(args) -> int:
    keys = PostgresApiKeyStore(_engine()).list_for_tenant(args.tenant)
    if not keys:
        print(f"no keys for tenant {args.tenant!r}")
        return 0
    # Revoked keys are shown too: an audit needs to see what WAS live.
    print(f"{'key_id':<14} {'state':<9} {'scopes':<15} {'last used':<22} label")
    for k in keys:
        state = (
            "revoked"
            if k.revoked_at
            else "expired"
            if k.expires_at and k.expires_at <= datetime.now(UTC)
            else "live"
        )
        print(
            f"{k.key_id:<14} {state:<9} {','.join(s.value for s in k.scopes):<15} "
            f"{str(k.last_used_at or 'never'):<22} {k.label}"
        )
    return 0


def _revoke(args) -> int:
    if _service().revoke(args.key_id, actor=_operator()):
        print(f"revoked {args.key_id}")
        return 0
    # Distinguished on purpose: "already revoked" and "no such key" are
    # different facts, and an operator mid-incident needs to know which.
    print(f"nothing to revoke: {args.key_id} is unknown or already revoked")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    issue = sub.add_parser("issue", help="mint a new key")
    issue.add_argument("tenant")
    issue.add_argument(
        "--scopes",
        nargs="+",
        default=["search"],
        choices=[s.value for s in Scope],
        help="default is search only -- what a storefront should hold",
    )
    issue.add_argument("--sites", nargs="*", default=[], help="empty means all sites")
    issue.add_argument("--label", default="", help="e.g. 'acme storefront prod'")
    issue.add_argument("--expires-days", type=int, default=None)
    issue.set_defaults(fn=_issue)

    lst = sub.add_parser("list", help="every key for a tenant, including revoked")
    lst.add_argument("tenant")
    lst.set_defaults(fn=_list)

    rev = sub.add_parser("revoke", help="revoke a key by id")
    rev.add_argument("key_id")
    rev.set_defaults(fn=_revoke)

    args = parser.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
