# Anvi

**Commerce search, built as an Endeca migration instrument.** Parity features exist
so an Endeca deployment can be moved across and *measured* rather than argued
about; the differentiator is semantic retrieval and a merchandiser workbench that
explains itself.

*Anvi* — from Sanskrit **अन्वेषण** *anveshaṇa*: search, seeking, investigation.

> The Python package is `csearch` and stays that way. A brand is what customers
> read; a package name is what imports resolve. See [docs/BRANDING.md](docs/BRANDING.md).

---

## Start here

**[docs/OVERVIEW.md](docs/OVERVIEW.md)** — the whole system in one document: what it
is, how it works, what was measured, what is deployed, and what does not work.

| | |
|---|---|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Diagrams, data flow, the 10-stage query pipeline |
| [SECURITY.md](docs/SECURITY.md) | Gap analysis and the seven items, all built |
| [HARDENING.md](docs/HARDENING.md) | The self-hosted customer's guide |
| [PRIVACY.md](docs/PRIVACY.md) | Behavioural data, consent, subject rights |
| [BRANDING.md](docs/BRANDING.md) | Why the package is not renamed |
| `CLAUDE.md` | Working hub — including every trap this repo has paid for |

## Run it

```bash
./ops/bin/start-dev.sh          # Postgres + Solr
./ops/bin/init-db.sh            # application schema  -- REQUIRED after every test run
./ops/bin/init-workbench.sh     # Django + Wagtail    -- REQUIRED after every test run
uv run pytest                   # 798 tests
uv run uvicorn csearch.api.app:app --port 8080
```

The API and the merchandiser workbench are **one process**: the workbench is a
Django/Wagtail app mounted at `/workbench/` inside the FastAPI application.

## The one rule everything follows

> **Postgres is the source of truth. Solr is a disposable projection.**

Any Solr collection can be rebuilt from Postgres — which is why reindex is
blue/green with verify-before-swap, and why behavioural events never enter Solr
(a rebuild would undo a GDPR erasure).
