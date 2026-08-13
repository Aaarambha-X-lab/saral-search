# Gemini consult — Solr e-commerce search platform

- Date: 2026-08-11
- Model: gemini-3.5-flash
- finishReason: STOP
- Output chars: 11295
- Usage: {'promptTokenCount': 3689, 'candidatesTokenCount': 2868, 'totalTokenCount': 10548, 'promptTokensDetails': [{'modality': 'TEXT', 'tokenCount': 3689}], 'thoughtsTokenCount': 3991, 'serviceTier': 'standard'}

---

Here is my direct, opinionated, and prioritized architectural assessment of SaralSearch.

---

### A. E-Commerce Reality Check

#### 1. What a merchandiser does every single day that is missing
Your current architecture assumes merchandisers write rules like developers write code. They do not. 
*   **The Missing Daily Workflow:** **Visual Grid Merchandising (Slotting/Boosting).** A merchandiser’s daily job is looking at a search result page for a high-volume query (e.g., "dresses") and visually dragging the high-margin, high-inventory items to positions 1–5, burying out-of-stock items, and pinning a promotional banner to slot 6. 
*   **The Week One Ask:** **"Where is the visual preview grid?"** If they have to manually type SKU IDs into a Pydantic-validated text box to "pin" products, your migration will fail. They will also demand **Temporal Campaign Scheduling** (e.g., "Run this Nike boost rule from Friday 00:00 to Sunday 23:59"). Your rules engine must support start/end timestamps natively.

#### 2. E-commerce-specific search behavior structurally missing
*   **Product Variants and Rollups (The Parent-Child Problem):** If a shoe has 3 colors and 10 sizes, indexing them as 30 flat documents will flood the first page with the same shoe. Indexing only the parent document means you cannot match vector searches for "red running shoe" if the parent is only named "Pegasus 40". 
    *   *What to do:* Index at the variant level. Use Solr’s `Result Grouping` (`group=true` and `group.field=parent_id`) or the `Collapse` and `Expand` search parsers. Do not do this in the Python application layer; it destroys pagination and facet counts.
*   **B2B Contract Catalogues (Entitlements):** In B2B, User A from Account X can buy 5,000 SKUs at Price Tier 1. User B from Account Y can buy 10,000 SKUs at Price Tier 2. 
    *   *What to do:* This is a hard security constraint, not a ranking boost. You must pass the account's entitlement ID as a filter query (`fq`) directly into Solr. For the vector branch, you must use Lucene’s native kNN pre-filtering (passing the entitlement filter into the `filter` parameter of the `{!knn}` query parser) so that vector search only considers entitled products.
*   **Browse/Category Navigation (Zero-Query):** A huge portion of traffic is navigating categories (e.g., `/category/shoes`), which is just a search with an empty query string and a category filter. Your pipeline’s `parse` and `retrieve` stages must handle `q=*` gracefully without failing on vector generation.

#### 3. The `layout[]` slot contract for headless storefronts
*   **My Bet:** **Keep the `layout[]` contract, but strictly enforce Server-Driven UI (SDUI).** 
*   Do not let Wagtail or your API return HTML or CSS. The storefront (React/Next.js) must own the presentation. Your API must return structured, typed JSON payloads (e.g., `{"type": "ProductGrid", "products": [...]}`). 
*   Modern headless developers love this because they can map your JSON `type` directly to their React components (`<ProductGrid data={results} />`). It prevents the storefront team from having to write complex layout logic.

#### 4. Pipeline latency defense (Lexical + Vector + RRF + Cross-Encoder)
*   **My Bet:** **The pipeline as described will choke on CPU under realistic traffic.** 
*   *Where it breaks:* Running a Cross-Encoder reranker on the top 50 documents in Python on CPU will add 30–80ms of latency per query. Combined with two Solr roundtrips (lexical + vector) and RRF serialization overhead, your p99 will exceed 200ms.
*   *Mitigation:* 
    1.  **Drop the Cross-Encoder for search.** Your RRF score is already 0.537. The marginal gain of a cross-encoder is not worth the massive CPU infrastructure cost in an air-gapped, single-tenant deployment.
    2.  **Two-Phase Fetch:** When doing RRF in Python, only fetch `id` and `score` from Solr for the top 100 results of each branch. Do the RRF math on IDs, and then execute a single, fast MGET against Solr (or Postgres) to hydrate only the final 24 documents displayed on the page.

---

### B. The Experience Manager Decision

#### 5. Attack the Wagtail decision
*   **My Bet:** **Wagtail is the right choice for CMS content, but using a page-tree CMS to manage search merchandising is a major architectural mistake.**
*   *What breaks:* Commerce is graph-based, not tree-based. A product category page for "Running Shoes" belongs under "Sportswear" and "Footwear". Wagtail’s strict hierarchical page tree forces you to create duplicate pages or complex alias systems. Furthermore, if you have 12 locales and 200 landing pages, managing 2,400 pages in Wagtail's tree UI becomes a usability nightmare.
*   *What to do instead:* Keep Wagtail strictly for *editorial content* (blogs, banners, landing pages). Keep your search merchandising rules in your flat Postgres schema (`rules/`). Do not let Wagtail own the search rules; it should only be a content source that your pipeline queries during the `page` stage.

#### 6. Was dropping brXM right?
*   **My Bet:** **Dropping brXM was 100% correct.** 
*   You cannot sell an "air-gapped, self-hosted" product that secretly calls home to Pendo and Segment, or requires a 24-month-delayed open-source version. 
*   The target buyer (the CIO migrating off Endeca) wants to escape massive licensing fees and complex Java/JCR stacks. Pitching a clean, modern Python-based stack that runs inside their VPC for a fraction of the infrastructure cost is a winning hand.

#### 7. Cartridge reference migration trap
*   **The Trap:** **Referential Integrity Failure.** If a merchandiser deletes a banner in Wagtail, the `content_id` referenced in your search rule becomes a dead link, causing a 404 or an empty slot on the live site.
*   *How to design the reference format now:*
    1.  **Strict Schema Versioning:** Use a URN format: `urn:cartridge:<type>:<id>:<version>` (e.g., `urn:cartridge:banner:123:v1`).
    2.  **Graceful Degradation:** The `PageStage` must handle missing or invalid `content_id`s silently. If a reference fails to resolve, drop the cartridge from the slot and log a warning. Never let a missing content reference crash the query pipeline.
    3.  **Two-Phase Hydration:** Do not fetch content from Wagtail during the retrieval loop. Your pipeline should return the layout with the unresolved `content_id`s, and a final `hydrate` stage should fetch the content in a single bulk query at the very end of the pipeline.

---

### C. Signals, Experimentation, Personalisation

#### 8. Minimum viable event schema
To avoid expensive retrofits, you must capture **position** and **session state** on day one.

```jsonc
{
  "event_id": "uuid-v4",
  "session_id": "session-uuid", // Stitched across anonymous and logged-in
  "user_id": "nullable-string",
  "timestamp": "ISO8601-UTC",
  "event_type": "impression | click | cart_add | purchase",
  "query_id": "the-search-request-id", // The join key
  "target_id": "SKU-12345",
  "position": 4, // 0-indexed rank. CRITICAL for position-bias correction.
  "context": {
    "locale": "en-US",
    "device": "mobile",
    "experiment_group": "RRF-vs-Weighted:B"
  }
}
```
*   *Why position is critical:* You cannot train a reranker or calculate true CTR without knowing *where* the user saw the product. A click on position 20 is worth 10x more relevance-weight than a click on position 1.

#### 9. GrowthBook for ranking experimentation
*   **My Bet:** **GrowthBook is the right choice for managing flags and calculating business metrics, but you cannot rely on standard A/B testing for search rankings.**
*   *The Trap:* Standard A/B testing (User A gets Lexical, User B gets Vector) takes weeks to reach statistical significance because search conversion is a low-probability event.
*   *What to do instead:* Build **Interleaving** into your query pipeline. Interleaving blends results from Algorithm A and Algorithm B into a single list (e.g., A1, B1, A2, B2) for *all* users. It measures which algorithm's results get clicked more relative to their position. Interleaving reaches statistical significance **100x faster** than standard A/B testing, allowing you to validate ranking changes in days rather than months. Use GrowthBook to assign users to the interleaving experiment, but calculate the interleaving preference metric in your own analytics.

#### 10. B2B Personalisation vs. Entitlements
*   **My Bet:** **Conflating entitlements with personalisation is a fatal architectural error.**
*   *The Difference:* Entitlements are a **hard security constraint** (a user *must not* see products outside their contract). Personalisation is a **soft preference** (a user *prefers* certain brands).
*   *What to do:* Entitlements must be resolved as a hard filter query (`fq`) in the `retrieve` stage. Personalisation (boosting preferred categories or brands based on user history) must be applied as a soft boost in the `rules` or `retrieve` stage. Never use boosting to enforce entitlements; a boost can be overridden by a strong text match, resulting in a user seeing products they are contractually forbidden from buying.

---

### D. Prioritisation

#### 11. Reordering the roadmap
Your current roadmap is back-to-front. You cannot build a search product without feedback loops.

**My Proposed Order:**
1.  **Phase 3: Event Capture (Day One).** You are flying blind without this. You cannot prove your "measurably better" pitch without baseline metrics.
2.  **Phase 4: Wagtail Integration (Content Hydration).** Necessary to make the Experience Layer functional.
3.  **Phase 2: Live Preview & Draft State.** Merchandisers will refuse to use the tool if they cannot preview their changes before publishing.
4.  **Phase 5: Experimentation (GrowthBook + Interleaving).** Necessary once you have live traffic to validate ranking changes.
5.  **Phase 6: Personalisation (B2B Entitlements first, Segment-level second).** Drop user-level personalisation entirely for now.

#### 12. The single highest-risk assumption
*   **The Assumption:** **"Merchandisers will accept a black-box RRF/Vector combination because it has higher nDCG."**
*   *Why it's high risk:* Merchandisers spent 15 years tuning exact keyword rules in Endeca. If they search "red shoes" and see a vector match for "crimson sneakers" *above* their pinned "red shoes" because of RRF, they will declare your system broken and block the migration.
*   *How to test cheaply:* Build a **"Parity Debugger"** tool. Input 100 top queries from the prospect's current site, run them through SaralSearch and Endeca, and show a side-by-side comparison with diffs. If the diffs are too wide, give them a "Strict Endeca Mode" toggle (which disables vector/RRF and uses pure lexical + rules) so they can migrate safely and opt-in to vector search gradually.

#### 13. What is NOT on your roadmap that should be
*   **Zero-Results & Low-CTR Query Dashboard:** This is the first thing a merchandiser looks at every Monday morning. They need a UI that lists:
    1.  Queries that returned 0 results (so they can add synonyms).
    2.  Queries with high volume but low CTR (so they can fix the ranking or add a redirect).
*   Without this dashboard, your product is a black box that they cannot actively manage. Build this immediately after Phase 3 (Event Capture).
