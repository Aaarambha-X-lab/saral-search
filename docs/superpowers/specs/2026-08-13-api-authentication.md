# API authentication — replacing the `X-Tenant-Id` placeholder

Status: **design, approved 2026-08-13 (Ajay).** Item #1 of `docs/SECURITY.md`.

## The hole being closed

`X-Tenant-Id` is a plain header. Anyone past Apache can read and write **any** tenant's catalogue,
rules, synonyms and pages. Tenant isolation is a query filter rather than a boundary, and that filter
has already failed once (CLAUDE.md trap #8): two tenants sharing a `site_id` saw each other's
products, and the tenancy tests missed it because they covered *rules* and not *products*.

## D1 — Two callers, two mechanisms (Ajay)

| Caller | Mechanism | Why |
|---|---|---|
| Customer's **storefront** — machine, high volume | **API key**, per tenant | No human, no browser, no redirect flow. Must survive a machine restarting at 3am with no interaction. |
| **Merchandiser** — human | **OIDC** to the customer's own IdP | Their SSO, their offboarding. A person leaving the customer's company must lose access without us being told. |

## D2 — 1a before 1b: the API is the hole, the workbench is not

The workbench already derives tenancy from a Django **session** via `WorkbenchProfile`, and ignores a
`?tenant=` in the URL. It is not spoofable today.

So **API keys ship first**, because that is where the actual vulnerability is. OIDC replaces the
workbench's local Django login later — a procurement requirement, not a security hole. This document
covers **1a**.

## D3 — SHA-256, deliberately NOT bcrypt/argon2

An API key is **256 bits of random**, not a human password. The slow-KDF argument does not apply: a
password needs stretching because it has perhaps 30 bits of entropy and is guessable, whereas a
256-bit random key cannot be brute-forced regardless of how fast the hash is.

Using bcrypt here would be actively harmful: it is deliberately ~100 ms, and this runs on **every
search request**. It would multiply p50 latency by roughly fifty — against a pipeline currently
answering in ~159 ms — while adding no security whatsoever.

So: `sha256(secret)`, stored, compared in constant time.

> If a *password* is ever stored anywhere in this system, that decision does not transfer. This
> reasoning is specific to high-entropy machine credentials.

## D4 — Key format: a public id plus a secret

```
sk_live_<key_id>_<secret>
   └─ 12 chars ─┘ └─ 43 chars, 256 bits base64url ─┘
```

- `key_id` is **public** and indexed. Lookup is by `key_id`, so verification is one indexed row read
  rather than a scan-and-compare across every key in the table.
- Without a public id, verification would have to hash the candidate against every stored key —
  O(keys) per request, and a timing signal.
- The prefix `sk_live_` makes the credential recognisable in a log or a git diff, which is what lets
  a secret scanner catch it. Leaking is inevitable; being greppable is the mitigation.
- The full key is displayed **once**, at creation. We store only the hash, so we cannot show it
  again — and a system that can re-display a key is a system where an attacker with database access
  gets every key.

## D5 — Scopes: a storefront key must not be able to write

| Scope | Grants |
|---|---|
| `search` | `POST /search`, `GET /pages/resolve` |
| `admin` | everything: rules, synonyms, pages, feed, reindex |

The storefront is the most exposed credential — it sits in an application that talks to the public
internet. It must not be able to rewrite merchandising or reindex the catalogue.

A key carries a **set** of scopes, so one key can hold both where a customer genuinely wants that,
but the default issued to a storefront is `search` alone.

## D6 — `site_id` is checked, not merely carried

A key names the sites it may act on. A request for a `site_id` the key does not list is **403, not a
silently empty result** — an empty result set looks like "no products matched" and would send a
customer debugging their catalogue instead of their credential.

An empty site list means "all sites for this tenant", which is what a single-site deployment wants
without ceremony.

## Model

```
api_keys
  key_id       text PK        public, indexed, in the credential
  key_hash     text NOT NULL  sha256 of the secret
  tenant_id    text NOT NULL
  sites        jsonb          [] means every site in the tenant
  scopes       jsonb NOT NULL ["search"] | ["admin"] | both
  label        text           human note: "acme storefront prod"
  created_at   timestamptz
  expires_at   timestamptz    NULL = no expiry
  revoked_at   timestamptz    NULL = live
  last_used_at timestamptz    for finding keys nobody uses
```

`last_used_at` exists so an operator can answer "is this key still needed?" before rotating it.
Written on a **best-effort** basis: a failure to record it must never fail the request, because a
telemetry write is not worth a 500 on a shopper's search.

## Request shape

```
Authorization: Bearer sk_live_<key_id>_<secret>
```

Standard `Authorization`, not a bespoke header — it is what proxies, SDKs and secret scanners already
understand, and what keeps credentials out of URLs and therefore out of access logs.

`X-Tenant-Id` is **deleted**, not deprecated. Leaving it accepted-but-ignored would mean a caller
believing they had switched tenant while silently acting on another.

## Failure modes, and what each returns

| Case | Status | Why |
|---|---|---|
| No `Authorization` header | **401** | Missing credential |
| Malformed / unknown `key_id` | **401** | |
| Wrong secret | **401** | Identical response and timing to unknown key — a different one would let an attacker enumerate valid `key_id`s |
| Expired or revoked | **401** | |
| Valid key, scope not held | **403** | The credential is real; the permission is not |
| Valid key, `site_id` not listed | **403** | Never an empty result (D6) |

401 never says *which* part was wrong.

## Migration

The existing 548 tests authenticate with a header. They gain a fixture-issued key. The rewrite is
mechanical but is expected to be informative: it will show which tests were exercising tenancy and
which were merely passing a string — the same way moving the `Services` singleton revealed that
`tests/api/conftest.py` had been overriding an attribute nothing read.

## Explicitly not in this piece of work

- **OIDC for the workbench** (1b) — the workbench is not spoofable today.
- **Rate limiting per key.** It belongs with the key, but it is item #5 and needs request logging.
- **mTLS.** A customer's VPC may require it; it is a deployment concern, not an application one.
- **Key scoping to an IP range.** Reasonable later; not worth the operational burden before a
  customer asks.
