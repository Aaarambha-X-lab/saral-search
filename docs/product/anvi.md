%%PAGE class=lead
## Anvi in one page

<div class="v"><img src="diagrams/06-measured.jpg" alt="Measured Amazon ESCI relevance benchmark"></div>

<div class="cols">

**Oracle Endeca is end-of-life.** So, effectively, are ATG and WebSphere Commerce
as search platforms. Thousands of large retailers still run revenue through them,
and those migrations stall for two reasons that have nothing to do with the
engine.

**Nobody can prove the replacement is as good.** Ranking decisions get made on
demonstrations rather than measurements, so the decision keeps getting deferred.

**Years of merchandising configuration would have to be rebuilt** in a new
vendor's model — and the merchandisers who own that configuration correctly see
it as risk with no upside for them. Migrations die in that room, not in
procurement.

Anvi is built as a **migration instrument**. It preserves the Endeca conceptual
model so merchandisers do not retrain. It explains every ranking decision, so
disagreements are settled by evidence. And it ships the evaluation harness that
produced the chart above, so a customer can run it on **their** catalogue and
their own judgements before switching.

It runs entirely inside the customer's own infrastructure.

</div>

%%PAGE class=split
## What happens to the configuration you already own

<div class="v"><img src="diagrams/02-migration-map.jpg" alt="Portable merchandising migration map to Anvi In-VPC"></div>

<div class="cols">

The table is the whole pitch. A merchandiser who moves across sees **pages,
triggers, cartridges, boosts, pins** — the vocabulary they already have — rather
than a new model to be retrained on.

That is a deliberate constraint, and it costs us. Depth-before-breadth
resolution, composition within a single winning page, triggers as identity: none
of these are how a greenfield product would be designed in 2026. They are how
Endeca worked, and preserving them is what makes the configuration portable.

**One row is honest about a gap.** Endeca's thesaurus supported broader and
narrower term relationships. Anvi has synonyms only — equivalent sets and one-way
expansion — and a thesaurus is roadmap, not shipping.

**And one row deserves scrutiny.** Endeca's MDEX was an in-memory C++ engine with
a reputation for sub-10ms responses. Anvi is Lucene. Section *Deployment* is
explicit about what that means and what is not yet built.

</div>

%%PAGE class=hero
## The product, actually running

<div class="v big"><img src="screens/console.png" alt="Anvi search console"></div>

<div class="cap">A real request against 4,998 real products. The query <b>quiet bathroom fan</b> returns 186 hits in a 51 ms round trip; the top result carries a merchandiser's <b>PIN</b>; two rule-driven banners occupy the hero zone; the right-hand rail shows the per-stage cost of the request and names the three rules that fired.</div>

%%PAGE class=split
## Every stage of the request, and what it costs

<div class="v"><img src="diagrams/03-pipeline.jpg" alt="The eleven-stage deterministic pipeline"></div>

<div class="cols">

**The order is the design.** Each stage may only shape what follows it, and two
orderings were bought with real defects.

*Synonyms before rules.* Reversed, a rule matches the raw query while retrieval
uses the expanded one — so a merchandiser's rule silently stops applying to the
searches it was written for.

*Page before rules.* The page is the baseline layout and rules layer on top.
Reversed, a merchandiser's override renders **below** the thing it was meant to
override.

**Attributes before spell.** `blackish` is a variant of a catalogue colour, not a
typo. The speller would have suggested `blackest` — two edits — over `black`,
which is three. Resolving against the index's own vocabulary first stops the
speller from confidently correcting a word that was already right.

**Retrieval is 9.7 ms of a 51 ms request.** Almost everything else is
bookkeeping. That ratio is why the reranker — which triples the total — is opt-in
per request rather than a global setting.

</div>

%%PAGE class=hero
## "Why is this page showing?"

<div class="v big"><img src="screens/inspector.png" alt="Resolution inspector"></div>

<div class="cap">The resolution inspector, on a real navigation state. Three candidates were considered and each carries a <b>different verdict with a different fix</b>: a page that does not exist, a page that exists but was never published, and the page that actually renders. This is the screen we have found no equivalent of in the products we looked at.</div>

%%PAGE class=split
## The walk, and why the verdicts are separate

<div class="v"><img src="diagrams/04-resolution.jpg" alt="Deterministic page resolution walk"></div>

<div class="cols">

**Depth before breadth.** A deeper navigation state outranks a shallower one, and
specificity is *derived from the path* — there is no priority integer for anyone
to tune, and therefore no two-people-tuning-the-same-number problem.

**Composition happens within the winning page, never across pages.** That one
sentence is the whole resolution model.

**Status and schedule filter candidacy**, not output. A draft, an expired
campaign or a not-yet-live page simply does not compete, so the next-deepest
candidate wins with no special casing — and a draft can never reach a shopper.

**A segment page beats a generic page at the same depth only.** Personalisation
and A/B testing are the same mechanism, which means there is one place to look
when asking why something applied.

The verdicts exist because *"not configured"* and *"configured but unpublished"*
are opposite problems. One is fixed by creating a page; the other by publishing
the one that already exists. A single "no page found" message would send the
merchandiser to the wrong screen.

</div>

%%PAGE class=hero
## The merchandiser's screens

<div class="grid2">
<div><img src="screens/tree.png" alt="Trigger tree"><div class="cap">The trigger tree — every configured navigation state, which inherit, and which carry unpublished drafts.</div></div>
<div><img src="screens/editor.png" alt="Page editor"><div class="cap">The page editor. The palette offers only what the template permits in that slot, and every form is generated from the same schema the API validates against.</div></div>
</div>

<div class="cols">

**Wagtail is the admin shell, not the data model.** Pages and widgets stay
pydantic; the only Django model in the project binds a login to exactly one
tenant. That binding is what makes the tenant unspoofable — every screen reads it
from the session, and a `?tenant=` in the URL is ignored.

**The forms are generated from `model_json_schema()`**, so a new widget type gets
its editor automatically and the screens cannot drift from what the API accepts.

**The editor refuses silently-broken configuration.** A carousel with no products
renders an empty box that looks like a styling bug, so nobody reports it; it is
rejected at write time instead. A boost factor of exactly 1.0 is refused for the
same reason — it looks configured and does nothing.

**Every write is audited and the actor is required.** The API records the key id,
the workbench the username. There is no default, because "we could not determine
who" must never look like a real actor.

</div>

%%PAGE class=hero
## Fixing a bad search without a deployment

<div class="grid2">
<div><img src="screens/health.png" alt="Query health"><div class="cap">Query health leads with the <b>fallback rate</b>, not the zero-result count — see opposite.</div></div>
<div><img src="screens/synonyms.png" alt="Synonyms"><div class="cap">Synonyms are query-side, so an edit takes effect on the next search rather than the next reindex. A failing query in Query Health opens this screen with the term already filled in.</div></div>
</div>

<div class="cols">

**Index-side synonyms would need a full reindex for every edit.** In practice that
means "customers search for *trainers* and get nothing" never gets fixed, because
fixing it requires a rebuild and a deployment window. Query-side expansion takes
effect on the next query.

**Enabling a synonym once broke the query it was meant to fix.** Under the default
match mode, `(shoe OR sneakers)` with `mm=100%` returns **zero** — edismax applies
the minimum-match to the OR'd clauses and demands both. Every synonym unit test
passed while the feature was broken in production. Expansion now emits
`+(shoe OR sneakers)` when all terms are required.

**The screens are connected on purpose.** A screen that cannot be reached from the
screen that found the problem does not get used.

</div>

%%PAGE class=split
## The metric that was specced wrong

<div class="v"><img src="screens/timeline.png" alt="Schedule timeline"></div>

<div class="cols">

Query Health was originally specified around the **zero-result count**. In
production that number is nearly always small, and it is misleading.

When the strict pass finds nothing, the pipeline loosens and tries again. So a
failing query rarely returns *nothing* — it returns **the wrong things**, which is
worse, because nobody reports the wrong things as broken. Measured on production:
a nonsense query returned **207 results**.

So the screen leads with the **fallback rate** — the proportion of queries that
only matched after the strict pass gave up. In the screenshot opposite that is
10.0%, one query in ten.

**Click-through data is deliberately absent.** Behavioural capture is off by
default, and a CTR column of zeros reads as "nobody clicked" rather than "not
measured". A merchandiser would act on it.

**Above:** the schedule timeline, which exists because overlapping campaigns
across time are the one thing the tree cannot show.

</div>

%%PAGE class=split
## Hybrid retrieval, and why the fusion is not in Solr

<div class="v"><img src="diagrams/01-architecture.jpg" alt="In-VPC master architecture"></div>

<div class="cols">

Two branches run per request: **lexical** (edismax) and **dense vector**
(`multilingual-e5-small`, 384 dimensions, ONNX on CPU). They are combined with
Reciprocal Rank Fusion:

<div class="formula">score(d) = Σ<sub>m</sub> w<sub>m</sub> / (k + rank<sub>m</sub>(d)) &nbsp;&nbsp; k = 60</div>

**Fusion is on rank, never on raw score.** Lexical scores are unbounded and
cosine similarity is 0–1, so any additive combination is dominated by whichever
branch happens to have the larger scale — and that scale shifts with the corpus,
so the bug appears in production rather than in testing.

**It happens in the application, not in Solr.** Solr resolves `rq={!rerank}`
together with `sort` by keeping the rerank and **silently discarding the sort**.
Running the branches separately and merging is what lets a sort stack and
semantic ranking both survive; the adapter raises rather than allow the
combination.

**Vector queries are POST, never GET.** A real 384-dimension vector serialises to
roughly 8,950 characters — past Jetty's 8,192-byte header limit, which returned
HTTP 414 on *every* semantic query. It hid behind 77 green tests because the only
vector fixture was `[0.1, 0.2]`.

**Entitlements are applied as a filter query during retrieval**, before scoring
or reranking — not to the results afterwards.

</div>

%%PAGE class=split
## Several systems each know part of the truth

<div class="v"><img src="diagrams/05-ingestion.jpg" alt="Multi-source claims ingestion and blue/green reindex"></div>

<div class="cols">

**Claim-based ingestion.** The PIM claims the title, the ERP claims the price, the
WMS claims stock. No single source writes a whole product, and **source
precedence** — whose PIM beats whose ERP — is configuration, per domain.

**The monotonic guard always reports what it dropped.** A source replaying an
older export has its stale records discarded and the response says
`dropped_stale`. Without that, the sending system reads "accepted" and believes
it updated everything.

**Orphan replay.** Records whose resolution key does not yet resolve are held and
retried rather than discarded. A rising orphan count is a health signal: two
sources disagree about identity.

**Postgres is the source of truth; Solr is a disposable projection.** Two
consequences follow. Reindexing is blue/green, so a bad build never serves
traffic. And behavioural events never enter Solr — if they did, a rebuild would
silently undo a GDPR erasure, and "we deleted it" would be true for a few hours
and then quietly false.

**Roadmap, stated plainly:** there are no platform connectors. The adapter
contract is defined and stable; no connector for ATG, WebSphere, Shopify or SFCC
has been written.

</div>

%%PAGE class=split
## Security, and what it is actually resting on

<div class="v"><img src="screens/preview.png" alt="Preview"></div>

<div class="cols">

**The tenant comes from the credential.** There is no header or body field that
can change it; `X-Tenant-Id` is deleted from the request. **Scopes are exactly
what was written on the key** — `admin` does not silently imply `search`, so a
storefront key cannot rewrite merchandising.

**Document-level entitlements** are applied during retrieval — in B2B commerce
different customers see different catalogues.

**Tenant isolation is a tested boundary at two layers** — every route, and every
storage method that accepts a tenant. Both are needed, and that was demonstrated:
removing the tenant filter from one workbench-only store method left all 17 route
tests green.

**The audit trail is append-only and written inside the same transaction as the
change it records**, so the two commit or roll back together.
Any other arrangement produces one of two lies after a crash: a change nobody
made, or a record of a change that never happened.

> ⚠️ That is an **application** guarantee, not a database one. A customer who must
> resist database-level access needs INSERT-and-SELECT-only grants.

**Above:** preview — the only caller allowed to include drafts.

</div>

%%PAGE class=split
## Privacy: nothing collected unless it is switched on

<div class="v"><img src="screens/console-semantic.png" alt="Semantic search"></div>

<div class="cols">

Anvi processes **no personal data by default**. The product catalogue contains
none, and behavioural capture does not run unless a pepper is configured.

**Consent is an input with no default.** The storefront states it per event, and
`unknown` is treated as denied — consent is opt-in under GDPR and India's DPDP
Act, and silence is not permission.

**Identifiers are pseudonymised at the boundary** with a keyed hash, so the raw
identifier is never stored. Subject access and erasure are real operations, and
retention is enforced by a scheduled job rather than a policy document.

> **Pseudonymisation is not anonymisation.** Under GDPR and DPDP a pseudonymised
> record remains personal data. It reduces risk and contains breaches; it does
> not remove obligations.

**`query_log` is best-effort and `audit_log` is atomic**, and the contrast is
deliberate: telemetry must never fail a shopper's search, and evidence must never
be lost.

**Above:** the same query with semantic retrieval enabled.

</div>

%%PAGE class=table
## What is shipping, and what is not

<div class="cols3">

**Shipping**

- Lexical retrieval, edismax, configurable match modes
- Stemming, tokenisation, lower-casing
- Synonyms — query-side, merchandiser-editable
- Semantic / vector retrieval, multilingual
- Hybrid fusion (RRF), in the application layer
- Cross-encoder reranking, opt-in per request
- Spelling correction / did-you-mean
- Query expansion via attribute resolution
- Guided navigation and faceting
- Landing pages by trigger, cartridges, zones
- Boost, bury, pin, redirect
- Scheduling and campaign windows
- Audience segmentation and A/B variants
- Document-level entitlements
- Multi-tenancy with tested isolation
- Merchandiser workbench, 8 screens
- The resolution inspector
- Relevance evaluation harness (nDCG)
- Query analytics with fallback rate
- Append-only audit trail
- API keys, scopes, rate limiting
- Behavioural capture with consent and DSAR *(off by default)*
- Blue/green reindex
- Feed ingestion with precedence and monotonic guard

**Roadmap — not built**

- Platform connectors (ATG, WCS, Shopify, SFCC)
- Recommendations
- Thesaurus relationships
- SEO URL resolution
- **Distributed Solr, replication, high availability**
- Learning to rank *(needs real click traffic)*
- SSO / OIDC for merchandisers
- Approval workflow

**Cross-lingual: works, but is not yet good**

A Spanish query against an English catalogue used to return air vents. *Measured
2026-08-15:* the cause was ours, not the model's.

When the strict lexical pass found nothing, the pipeline loosened to match-any —
which matches the Spanish preposition **"de"**, present in nearly every Spanish
title in the corpus. That pulled in 38 arbitrary products, and they carry fusion
weight 1.0 against the vector branch's 0.4. They won.

Trying the vector branch **before** loosening moved the first real ventilation fan
from **rank 26 to rank 6** for *"ventilador de techo"* — Panasonic WhisperCeiling
and WhisperValue units, found from Spanish with no Spanish in the catalogue at
all (`ventilador`: 0 documents).

**It is a working mechanism, not yet a good experience.** Ranks 1–5 are still
unrelated. We present it as retrieval that works cross-lingually, not as
cross-lingual search a shopper would enjoy.

</div>

%%PAGE class=split
## Deployment, and the gap that matters most

<div class="v short"><img src="diagrams/01-architecture.jpg" alt="In-VPC deployment boundary"></div>

<div class="cols">

**One process** serves the API and the workbench. Solr and Postgres bind to
localhost; the customer's proxy is the only public door. Because the customer
holds all data, Anvi is not a processor under GDPR or DPDP — a meaningful legal
simplification for a regulated retailer.

**Multiple nodes, each rebuilt from Postgres.** `add-search-node.sh` pushes the
validated configset, projects every document, and refuses to report success
unless the new node holds the same count as an existing one. A parity test then
asserts the nodes return the same results **in the same order** — which caught a
real defect: two nodes with identical documents and identical scores ranked ties
differently, because Lucene orders equal scores by insertion order. Behind a load
balancer that is a shopper seeing a product twice on page 2.

> **The honest gap, narrowed but not closed.** Adding a node is a command
> somebody runs, and routing between nodes is the customer's load balancer.
> There is no automatic failover and no automatic replacement. `ops/HA.md` is
> the contract a proxy has to satisfy, not a proxy.
>
> The reason to say so rather than write "highly available": Endeca's MDEX had a
> reputation for reliability, and we would rather name what an operator still
> has to do here than have them find it in a proof-of-concept.


**The intended path is not SolrCloud.** Postgres is the source of truth and the
search nodes hold no state, so scaling is horizontal: stateless API+Solr nodes
behind a load balancer, each rebuilt from Postgres — no ZooKeeper ensemble.

**It is not built, and nothing above should be read as if it were.**

</div>

%%PAGE class=split
## The name, and how to read the numbers

<div class="v"><img src="diagrams/06-measured.jpg" alt="Measured Amazon ESCI relevance benchmark"></div>

<div class="cols">

**Anvi** comes from the Sanskrit **अन्वेषण** *(anveshaṇa)* — *search, seeking,
investigation.* Two syllables, *AHN-vee*: it can be spelled over a phone call and
read correctly by someone who has never seen it, and it is a real word for what
the product does rather than a coined syllable. Internally the Python package
remains `csearch`; a brand is what customers read, a package name is what imports
resolve.

**How relevance was measured.** 4,998 products from the Amazon ESCI dataset with
5,482 human relevance judgements across 191 queries, graded Exact / Substitute /
Complement / Irrelevant. Metric nDCG@10. Latency figures marked *production* were
measured on 4 CPU cores with no GPU.

**A claim we retracted.** An earlier internal measurement showed vector retrieval
beating lexical by a wide margin. It had been measured against a judged set we
wrote ourselves, full of deliberate vocabulary mismatches — an exam written
around the candidate. Against human judgements vector **loses** to lexical.
Fusion wins because the two branches fail on *different* queries.

**The corpus is the judged set**, so production recall will be lower than these
figures. They rank configurations against each other; they are not a production
recall claim.

</div>
