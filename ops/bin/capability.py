#!/usr/bin/env python3
"""Enable and disable capabilities per tenant and pipeline.

🔴 THIS IS THE ONLY WRITE PATH. No API route may write `tenant_capability` --
tests/capability/test_cli.py scans src/csearch/api/ and fails if one does. If a
tenant admin could flip their own entitlements through the API, the tenant gate
would not be a gate.

🔴 A privacy-sensitive capability additionally requires --acknowledge-dpia, which
writes a row naming who acknowledged it and when. That flag exists so that starting
to collect personal data is a deliberate act with a named actor, never a
side effect of enabling something else.

Usage:
    ops/bin/capability.py list    --tenant acme
    ops/bin/capability.py enable  --tenant acme --name rerank  --actor ajay
    ops/bin/capability.py enable  --tenant acme --name signals --actor ajay \
                                  --acknowledge-dpia
    ops/bin/capability.py disable --tenant acme --name rerank  --actor ajay
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from sqlalchemy import create_engine  # noqa: E402

from csearch.capability.declare import CAPABILITIES  # noqa: E402
from csearch.capability.resolve import (  # noqa: E402
    CapabilityDependencyError,
    PipelineKey,
    validate_activation,
)
from csearch.capability.store import TenantCapabilityStore  # noqa: E402


def _engine():
    dsn = os.environ.get(
        "CSEARCH_DSN", "postgresql+psycopg://localhost/csearch_test"
    )
    return create_engine(dsn, future=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("list", "enable", "disable"))
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--pipeline", default="default")
    parser.add_argument("--name")
    parser.add_argument("--actor")
    parser.add_argument(
        "--acknowledge-dpia",
        action="store_true",
        help="required for a privacy_sensitive capability; records who acknowledged",
    )
    args = parser.parse_args()

    store = TenantCapabilityStore(_engine())
    key = PipelineKey(tenant_id=args.tenant, pipeline=args.pipeline)

    if args.action == "list":
        enabled = store.enabled_for(key)
        acked = store.privacy_acked(args.tenant)
        for name in sorted(CAPABILITIES):
            mark = "on " if name in enabled else "off"
            note = " (dpia acknowledged)" if name in acked else ""
            print(f"  {mark}  {name}{note}")
        return 0

    if not args.name or not args.actor:
        print("--name and --actor are required", file=sys.stderr)
        return 2
    if args.name not in CAPABILITIES:
        print(
            f"unknown capability {args.name!r}; known: {sorted(CAPABILITIES)}",
            file=sys.stderr,
        )
        return 2

    if args.action == "disable":
        store.set(key, args.name, False, actor=args.actor)
        print(f"disabled {args.name} for {args.tenant}/{args.pipeline}")
        return 0

    cap = CAPABILITIES[args.name]

    # NO AUTO-CASCADE. A missing prerequisite is an error the operator resolves
    # explicitly; it is never switched on for them.
    try:
        validate_activation(
            requested={args.name}, active=store.enabled_for(key)
        )
    except CapabilityDependencyError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if cap.privacy_sensitive and not args.acknowledge_dpia:
        print(
            f"{args.name} is privacy-sensitive: it starts collecting personal data.\n"
            f"Re-run with --acknowledge-dpia once a DPIA, a consent surface, a "
            f"retention period and a pepper-rotation policy are decided. Rotating "
            f"the pepper later ORPHANS existing rows and breaks erasure for them, "
            f"so it must be decided BEFORE the first event.",
            file=sys.stderr,
        )
        return 2

    if cap.privacy_sensitive:
        store.acknowledge(args.tenant, args.name, actor=args.actor)

    store.set(key, args.name, True, actor=args.actor)
    print(f"enabled {args.name} for {args.tenant}/{args.pipeline}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
