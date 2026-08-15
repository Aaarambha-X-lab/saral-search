# Naming — the product is **Anvi**, the package is `csearch`

Decided 2026-08-15 (Ajay). This document exists so that the split below is a
recorded decision rather than an inconsistency someone later "fixes".

---

## The name

**Anvi** — from Sanskrit **अन्वेषण** *anveshaṇa*: **search, seeking,
investigation**.

Chosen for two properties that had to hold together:

- **Global.** Two syllables, *AHN-vee*, spellable and sayable on a phone call in
  US/EU enterprise procurement. No language barrier, no diacritics, nothing to
  explain before the conversation can start.
- **Rooted.** It is a real word meaning the thing the product does, not a coined
  syllable. The category is full of abstract marks — Algolia, Coveo, Klevu,
  Unbxd, Constructor — and another abstract name would have added nothing.

It names the **category** rather than the positioning. Alternatives considered
that named the positioning instead — *Nirix* (निरीक्षण, inspection) and *Parix*
(परीक्षण, examination) — were rejected in favour of a name that says plainly what
the product is.

⚠️ **Anvi is also a common given name in India.** In copy and in search results
this is worth disambiguating: prefer **“Anvi Search”** or **“Anvi — commerce
search”** on first use, and secure the phrase rather than relying on the bare
word.

⚠️ **This is a naming decision, not legal clearance.** No trademark search has
been done. Before the name goes on a contract, a pitch deck or a domain, it needs
a proper TM search in the relevant classes and jurisdictions. That is a lawyer's
job, not an engineer's.

---

## 🔴 The code identifier stays `csearch`. Do not rename it.

`csearch` appears **628 times** across the source. It is the Python package, the
import path, the module namespace and half the docstrings.

**Renaming it would be pure cost:**

- every import, every test, every path in every ops script;
- `git blame` across the whole history becomes useless;
- the deployed venv, the systemd unit and `/opt/saral-search` all move;
- and *nothing a customer sees would change*, because the package name is not on
  any screen.

There is precedent in this org and it worked: **charteq → “SaralChart”** rebranded
the product while the code identifiers stayed `charteq`. The rule there is written
down as *“REBRAND … code identifiers stay `charteq`; NEVER rename.”* The same
applies here.

> **A brand is what customers read. A package name is what imports resolve.**
> Tying them together is a cost paid forever for a consistency nobody can see.

---

## Where the name appears, and where it does not

### Changed to “Anvi”

| Surface | Where |
|---|---|
| API title (OpenAPI, `/docs`) | `api/app.py` |
| Search console page title | `api/static/console.html` |
| Workbench browser title | `workbench/templates/workbench/base.html` |
| Wagtail admin site name | `workbench/settings.py` |
| Documentation headings | `docs/*.md`, `README.md` |

### Deliberately NOT changed

| Thing | Why |
|---|---|
| **`csearch`** package and all imports | See above. 628 references, zero customer visibility |
| **Repo name** `saral-search` | Renaming breaks every existing clone and remote. Rename it when there is a reason beyond tidiness — and if so, do it once, deliberately |
| **`/opt/saral-search`** on VPS3 | Moving the deploy root means moving the systemd unit, the venv and `.env` during a live deployment. Cost with no benefit |
| **Solr auth realm** `saral-search` | Changing it requires re-running `enable-solr-auth.sh` against production Solr — a real risk for a string nobody sees. It is cosmetic inside HTTP Basic auth |
| **Database name** `saral_search` | Renaming a live database to change a word |
| **Hostname** `search.aarambhax.net` | A DNS decision, not a code one. Change it when the brand gets its own domain |

The pattern: **rename what a customer reads; leave what a machine resolves.**

---

## If the repo is renamed later

Do it in one deliberate step, not gradually:

```bash
gh repo rename anvi --repo Aaarambha-X-lab/saral-search
# every clone, including VPS3:
git remote set-url origin https://github.com/Aaarambha-X-lab/anvi.git
```

GitHub redirects the old URL, so nothing breaks immediately — which is exactly
why a half-finished rename can sit unnoticed for months. Update VPS3's remote in
the same sitting or not at all.
