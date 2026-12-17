import type { EditorialPhotoSlug } from "@/modules/search/views/EditorialPhotoFigure";

export interface TopFeatureCardSpec {
  readonly eyebrow: string;
  readonly title: string;
  readonly summary: string;
  readonly metric: string;
  readonly sampleQuery: string;
}

export interface PersonaStorySpec {
  readonly id: string;
  readonly photoSlug: EditorialPhotoSlug;
  readonly eyebrow: string;
  readonly title: string;
  readonly narrative: string;
  readonly points: ReadonlyArray<string>;
  readonly caption: string;
  readonly primaryCta: string;
  readonly sampleQuery: string;
}

export interface ComparisonRowSpec {
  readonly criterion: string;
  readonly legacyOnPrem: string;
  readonly rentedSaas: string;
  readonly anvi: string;
}

export interface TimelineStepSpec {
  readonly phase: string;
  readonly title: string;
  readonly detail: string;
}

export const HERO_TOP_FEATURES: ReadonlyArray<TopFeatureCardSpec> = [
  {
    eyebrow: "01 · Hybrid BM25 + Vector RRF",
    title: "Lexical Precision + Semantic Rescue",
    summary:
      "Fuses Apache Solr 10 EDisMax with local 384-d ONNX vectors and exact SKU lookup in one pass.",
    metric: "+0.035 nDCG@10",
    sampleQuery: "quiet fan for bathroom",
  },
  {
    eyebrow: "02 · Cross-Lingual & Smart QA",
    title: "Multilingual Intent & Extractive Answers",
    summary:
      "Matches Spanish and regional shopper queries to English SKUs and answers product questions inline.",
    metric: "384-d CPU ONNX",
    sampleQuery: "ventilador de techo",
  },
  {
    eyebrow: "03 · Explainable Merchandising",
    title: "Pin-Safe Rules & Wagtail Workbench",
    summary:
      "Author pins, boosts, synonyms, and seasonal banners in /workbench/ with an 11-stage rank waterfall.",
    metric: "11-Stage Trace",
    sampleQuery: "ceiling fan",
  },
  {
    eyebrow: "04 · Sovereign In-VPC Runtime",
    title: "PostgreSQL Truth → Blue/Green Solr 10",
    summary:
      "Zero shopper queries leave your VPC. Reindex safely with verify-before-swap alias protection.",
    metric: "0 Bytes Egress",
    sampleQuery: "B07DK4XR2J",
  },
];

export const PERSONA_STORIES: ReadonlyArray<PersonaStorySpec> = [
  {
    id: "cross-lingual-merchandising",
    photoSlug: "story-cross-lingual-retail",
    eyebrow: "Use Case 01 · Retail Storefronts & Merchandising Control",
    title:
      "Understand natural-language shopper intent while keeping merchandisers in full control of every slot.",
    narrative:
      "Keyword-only search returns empty pages when shoppers search in Spanish or describe a quiet bathroom fan without matching catalog nouns. Black-box AI clouds override campaign pins. Anvi fuses BM25 with local 384-d ONNX vectors via RRF while enforcing your Wagtail pin, boost, and banner rules.",
    points: [
      "Cross-lingual 384-d multilingual-e5-small ONNX vectors running on CPU with zero per-query vendor fees",
      "Pin-safe MiniLM-L6 neural reranking and Extractive QA Smart Snippets for natural-language questions",
      "Explainable Wagtail Merchandiser Workbench (/workbench/) mounted inside the same FastAPI process",
    ],
    caption:
      "Flagship Home & Lifestyle Showroom — Live tablet verification of cross-lingual Spanish-to-English retrieval, campaign banners, and real-time DocValues stock updates.",
    primaryCta: "Run Cross-Lingual Spanish → English Demo",
    sampleQuery: "ventilador de techo",
  },
  {
    id: "platform-migration",
    photoSlug: "story-endeca-migration",
    eyebrow: "Use Case 02 · Enterprise Search Replacement (Coveo, Algolia, Elastic & Endeca)",
    title:
      "Consolidate rented search SaaS or legacy on-prem engines onto one auditable In-VPC stack.",
    narrative:
      "Whether you are eliminating runaway per-query SaaS bills (Coveo, Algolia, Constructor) or retiring aging on-prem Oracle Endeca and custom Solr/Elastic clusters, Anvi lets you replay production query logs and verify recall parity before switching live traffic.",
    points: [
      "Full guided navigation, disjunctive facets, Dynamic Navigation (DNE), and multi-level sort stacks",
      "Dedicated SKU, ASIN & part-number copyField branch that never regresses multi-word shopper queries",
      "Blue/green shadow reindexing from PostgreSQL 17 with automatic verify-before-swap alias protection",
    ],
    caption:
      "Catalog Taxonomy & Search Operations Studio — Auditing facet trees, SKU copyField rules, and ESCI benchmark recall (+0.035 nDCG@10) prior to zero-downtime cutover.",
    primaryCta: "Test Exact SKU & Facet Precision Live",
    sampleQuery: "B07DK4XR2J",
  },
];

export const COMPARISON_ROWS: ReadonlyArray<ComparisonRowSpec> = [
  {
    criterion: "Customer Data & Query Privacy",
    legacyOnPrem: "In-house, brittle maintenance burden",
    rentedSaas: "Every shopper query & catalog sent to vendor cloud",
    anvi: "100% inside your VPC · 0 bytes outbound egress",
  },
  {
    criterion: "Semantic & Cross-Lingual Recall",
    legacyOnPrem: "Manual synonym lists or bolted-on scripts",
    rentedSaas: "Metered per-request vector upcharges",
    anvi: "In-process ONNX 384-d RRF + MiniLM rerank (+0.035 nDCG@10)",
  },
  {
    criterion: "Merchandiser Explainability",
    legacyOnPrem: "Opaque XML rules or raw JSON configs",
    rentedSaas: "Black-box neural rank overrides pins",
    anvi: "11-stage per-query waterfall + pin-safe Wagtail Workbench",
  },
  {
    criterion: "Source of Truth & GDPR Erasure",
    legacyOnPrem: "Index drift across partial baseline updates",
    rentedSaas: "Vendor-locked proprietary index",
    anvi: "PostgreSQL 17 truth · Solr 10 disposable blue/green projection",
  },
  {
    criterion: "Annual Cost Structure",
    legacyOnPrem: "Heavy legacy license & operational overhead",
    rentedSaas: "Per-query & per-record fees that triple with traffic",
    anvi: "Predictable self-hosted stack on commodity CPU nodes",
  },
];

export const TIMELINE_STEPS: ReadonlyArray<TimelineStepSpec> = [
  {
    phase: "Step 01 · Day 1",
    title: "Deploy inside your VPC & connect catalog, price, and stock feeds",
    detail:
      "Point PIM, ERP, and inventory streams at PostgreSQL 17. Anvi merges multi-source fragments by precedence and embeds 384-d vectors locally on CPU.",
  },
  {
    phase: "Step 02 · Days 2–3",
    title: "Configure synonyms, facets, and merchandising campaigns",
    detail:
      "Import existing rules from Coveo, Algolia, Elastic, or Endeca into the Wagtail Merchandiser Workbench with full atomic audit history.",
  },
  {
    phase: "Step 03 · Days 4–5",
    title: "Replay production query logs & verify nDCG gains",
    detail:
      "Compare lexical baseline, RRF hybrid fusion, and cross-encoder reranking side-by-side on your real shopper queries before cutover.",
  },
  {
    phase: "Step 04 · Day 6+",
    title: "Atomic blue/green alias swap & zero-downtime go-live",
    detail:
      "Every reindex builds an isolated shadow collection and passes recall gates before flipping the live Solr 10 alias.",
  },
];
