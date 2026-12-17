export interface PipelineSkeletonStageSpec {
  readonly slot: string;
  readonly stepNumber: string;
  readonly title: string;
  readonly summary: string;
  readonly category: "core" | "capability";
  readonly detail: string;
  readonly inputs: ReadonlyArray<string>;
  readonly outputs: ReadonlyArray<string>;
}

export interface IngestionLaneSpec {
  readonly id: string;
  readonly name: string;
  readonly endpoint: string;
  readonly cadence: string;
  readonly summary: string;
  readonly guarantee: string;
}

export interface EsciBenchmarkRow {
  readonly configuration: string;
  readonly ndcg10: string;
  readonly recall50: string;
  readonly verdict: string;
}

export const PIPELINE_11_SKELETON: ReadonlyArray<PipelineSkeletonStageSpec> = [
  {
    slot: "parse",
    stepNumber: "01",
    title: "Parse & Normalization",
    summary: "Unicode NFKC & dimension tokens",
    category: "core",
    detail: "Normalizes whitespace, Unicode casing, locale context, and technical units.",
    inputs: ["Raw query q", "site_id", "locale"],
    outputs: ["QueryContext", "Normalized tokens"],
  },
  {
    slot: "synonyms",
    stepNumber: "02",
    title: "Synonym Graph",
    summary: "Pre-rule concept expansion",
    category: "capability",
    detail: "Expands equivalence and one-way sets from PostgreSQL before rules evaluate.",
    inputs: ["Tokens", "Postgres synonyms"],
    outputs: ["+(term OR syn) clauses"],
  },
  {
    slot: "page",
    stepNumber: "03",
    title: "Page Trigger Resolver",
    summary: "Depth-before-breadth hierarchy",
    category: "capability",
    detail: "Resolves published Wagtail/Experience pages across site, nav_state, and profile.",
    inputs: ["page_type", "nav_state", "profile"],
    outputs: ["Winning Page", "Zone cartridges"],
  },
  {
    slot: "rules",
    stepNumber: "04",
    title: "Merchandising Rules",
    summary: "Pins, boosts, buries, redirects",
    category: "capability",
    detail: "Produces engine-agnostic QueryPlan mutations with atomic audit attribution.",
    inputs: ["Expanded query", "Postgres rules"],
    outputs: ["elevate_ids", "exclude_ids", "boosts"],
  },
  {
    slot: "retrieve",
    stepNumber: "05",
    title: "Solr 10 Hybrid Retrieval",
    summary: "BM25 + 384-d HNSW + RRF + SKU lookup",
    category: "core",
    detail: "Fuses Solr 10 EDisMax BM25 and ONNX e5-small k-NN via RRF (k=60), plus ART & identifier branch.",
    inputs: ["QueryPlan", "384-d query_vector", "AttributePolicy"],
    outputs: ["Fused ResultSet", "Branch ranks & scores"],
  },
  {
    slot: "rerank",
    stepNumber: "06",
    title: "Cross-Encoder Rerank",
    summary: "Opt-in MiniLM-L6 (+0.035 nDCG)",
    category: "capability",
    detail: "Re-scores top-25 candidates via local ONNX ms-marco-MiniLM-L6-v2 while locking merchandiser pins.",
    inputs: ["Top-25 pool", "elevate_ids pin guard"],
    outputs: ["Calibrated rerank_score ordering"],
  },
  {
    slot: "navigate",
    stepNumber: "07",
    title: "Guided Navigation & DNE",
    summary: "Disjunctive facets & dynamic rank",
    category: "core",
    detail: "Computes facet trees and Dynamic Navigation Experience (DNE) entropy-ranked dimensions.",
    inputs: ["Solr facet counts", "Active filters"],
    outputs: ["Ordered refinements", "DNE order"],
  },
  {
    slot: "attributes",
    stepNumber: "08",
    title: "Governed Attributes",
    summary: "Registry policy & schema ledger",
    category: "core",
    detail: "Applies tenant AttributeRegistry labels and first-seen type conflict protection.",
    inputs: ["AttributePolicy", "AttributeTypeLedger"],
    outputs: ["Governed facet metadata"],
  },
  {
    slot: "spell",
    stepNumber: "09",
    title: "Did-You-Mean Speller",
    summary: "Zero-hit & fallback correction",
    category: "core",
    detail: "Suggests high-frequency index terms when strict retrieval loosens or finds 0 hits.",
    inputs: ["Solr terms dictionary", "match_fallback"],
    outputs: ["did_you_mean suggestion"],
  },
  {
    slot: "constraints",
    stepNumber: "10",
    title: "Entitlement & Window Guard",
    summary: "Tenant, B2B & schedule isolation",
    category: "core",
    detail: "Enforces cryptographic tenant scoping, entitlement tokens, and effective_from/to windows.",
    inputs: ["Principal.tenant_id", "entitlement_tokens"],
    outputs: ["Filtered in-window hits"],
  },
  {
    slot: "present",
    stepNumber: "11",
    title: "Layout & Smart Snippets",
    summary: "Deterministic zones & Extractive QA",
    category: "core",
    detail: "Assembles deterministic page slots, extractive QA Smart Snippets on question queries, and diag.",
    inputs: ["ResultSet", "Zones", "ExtractiveQAReader"],
    outputs: ["SearchResponse JSON", "11-stage diag"],
  },
];

export const INGESTION_3_LANES: ReadonlyArray<IngestionLaneSpec> = [
  {
    id: "lane-a",
    name: "Lane A · Canonical Multi-Source Feed",
    endpoint: "POST /feed/{domain}",
    cadence: "Domain-scoped assembly + ONNX hash-gated embedding",
    summary: "Merges PIM, ERP, WMS, and review fragments in PostgreSQL by source precedence before projecting to Solr 10.",
    guarantee: "Monotonic version guard + orphan replay queue",
  },
  {
    id: "lane-b",
    name: "Lane B · Fast Price & Stock DocValues",
    endpoint: "POST /price/{domain}",
    cadence: "In-place Solr DocValues atomic update",
    summary: "Mutates price and inventory watermarked fields directly without re-assembling or re-embedding text vectors.",
    guarantee: "Per-tenant watermark prevents stale export clobber",
  },
  {
    id: "lane-c",
    name: "Lane C · Bundle Dependency & Blue/Green Reindex",
    endpoint: "POST /relations & POST /admin/reindex",
    cadence: "Boundary-crossing patches + zero-downtime alias swap",
    summary: "Propagates stock zero-crossings to dependent bundles and rebuilds shadow Solr 10 collections from PostgreSQL.",
    guarantee: "Verify-before-swap (409 on failed gate, live alias untouched)",
  },
];

export const ESCI_MEASURED_BENCHMARKS: ReadonlyArray<EsciBenchmarkRow> = [
  { configuration: "Lexical BM25 (all_partial default)", ndcg10: "0.527", recall50: "0.494", verdict: "Strong exact & SKU baseline" },
  { configuration: "Dense Vector Only (e5-small 384-d)", ndcg10: "0.492", recall50: "0.575", verdict: "0 zero-result queries, cross-lingual recall" },
  { configuration: "Hybrid RRF Fusion (k = 60)", ndcg10: "0.537", recall50: "0.645", verdict: "+0.010 nDCG & highest recall@50" },
  { configuration: "Hybrid RRF + MiniLM-L6 Cross-Encoder", ndcg10: "0.569", recall50: "0.645", verdict: "+0.035 nDCG@10 (opt-in rerank=true)" },
];

export interface ArchitectureBlueprintSpec {
  readonly id: string;
  readonly slug: string;
  readonly tabLabel: string;
  readonly eyebrow: string;
  readonly title: string;
  readonly caption: string;
}

export const ARCHITECTURE_BLUEPRINTS: ReadonlyArray<ArchitectureBlueprintSpec> = [
  {
    id: "vpc-topology",
    slug: "01-architecture",
    tabLabel: "01 · In-VPC Topology",
    eyebrow: "Zero-Egress Customer VPC Boundary",
    title: "End-to-End In-VPC System Topology & Security Boundary",
    caption:
      "Every upstream feed, PostgreSQL 17 record, ONNX 384-d vector, Solr 10 shard, and Wagtail rule executes inside your VPC boundary.",
  },
  {
    id: "pipeline-11",
    slug: "03-pipeline",
    tabLabel: "02 · 11-Stage Pipeline",
    eyebrow: "Deterministic Request Lifecycle (~51 ms p50)",
    title: "One Search Request, End to End — All 11 Ordered Stages",
    caption:
      "Synonyms expand before rules, pages resolve before rules layer overrides, and pins lock before opt-in ONNX cross-encoder reranking.",
  },
  {
    id: "ingestion-reindex",
    slug: "05-ingestion",
    tabLabel: "03 · Claims & Blue/Green",
    eyebrow: "PostgreSQL 17 Source of Truth → Disposable Solr 10",
    title: "Multi-Source Claims Ingestion & Verify-Before-Swap Reindex",
    caption:
      "PIM, ERP, WMS, and DAM submit versioned claims; hash-gated ONNX embeds only changed text and swaps the live alias atomically.",
  },
  {
    id: "migration-map",
    slug: "02-migration-map",
    tabLabel: "04 · Platform Migration Map",
    eyebrow: "Endeca, Coveo & Algolia → Anvi In-VPC",
    title: "Portable Merchandising Vocabulary Without Vendor Lock-In",
    caption:
      "Maps legacy Experience Manager cartridges, SaaS boost/pin rules, facet hierarchies, and B2B filters directly onto Anvi equivalents.",
  },
  {
    id: "resolution-walk",
    slug: "04-resolution",
    tabLabel: "05 · Page Resolution Walk",
    eyebrow: "Actionable Merchandiser Diagnostics",
    title: "Deterministic Depth-Before-Breadth Page Resolution Walk",
    caption:
      "Separates 'absent (create one)' from 'draft (publish it)' and 'renders (live)' so merchandisers never debug blind.",
  },
  {
    id: "esci-measured",
    slug: "06-measured",
    tabLabel: "06 · ESCI Benchmark",
    eyebrow: "4,998 Products · 5,482 Human Relevance Judgements",
    title: "Measured Amazon ESCI nDCG@10 Relevance Gains",
    caption:
      "Hybrid RRF fusion (0.537) beats lexical (0.527) and vector alone (0.492); opt-in CPU cross-encoder reranking reaches 0.569 nDCG@10.",
  },
];

export const DEMO_SHOWCASE_QUERIES = [
  { query: "ceiling fan", badge: "85 Hits · Hybrid", desc: "Indoor/outdoor bronze & brushed nickel fans with promotional banner." },
  { query: "ventilador de techo", badge: "Cross-Lingual ES→EN", desc: "Spanish query retrieving English WhisperCeiling fans via 384-d e5-small." },
  { query: "dewalt drill", badge: "Power Tools", desc: "Exact brand + lexical BM25 + semantic fusion over ESCI catalog." },
  { query: "quiet fan for bathroom", badge: "Natural Language", desc: "Intent-driven query fused via Reciprocal Rank Fusion (k=60)." },
  { query: "how quiet is a bathroom exhaust fan?", badge: "Smart Snippet QA", desc: "Question intent triggering Phase 3 Extractive QA Smart Snippet." },
  { query: "B07DK4XR2J", badge: "Exact SKU / ASIN", desc: "Zero-regression dedicated identifier copyField branch." },
] as const;
