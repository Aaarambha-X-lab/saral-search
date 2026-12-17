import type { EditorialPhotoSlug } from "@/modules/search/views/EditorialPhotoFigure";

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
  readonly endeca: string;
  readonly rentedSaas: string;
  readonly anvi: string;
}

export interface TimelineStepSpec {
  readonly phase: string;
  readonly title: string;
  readonly detail: string;
}

export const PERSONA_STORIES: ReadonlyArray<PersonaStorySpec> = [
  {
    id: "endeca-migration",
    photoSlug: "story-endeca-migration",
    eyebrow: "For Enterprise Search & Platform Engineering Leaders",
    title:
      "Retire legacy Oracle Endeca on your schedule — measured by real recall, not vendor slide decks.",
    narrative:
      "Ripping out a decade of Endeca match modes, guided navigation trees, and SKU rules fails when teams guess. Anvi implements Endeca parity primitives natively on Apache Solr 10 and PostgreSQL 17 so you can replay production traffic and verify nDCG gains before cutover.",
    points: [
      "Native all_partial match modes, multi-level sort stacks, disjunctive facets, and Dynamic Navigation (DNE)",
      "Dedicated SKU, ASIN & part-number copyField branch that never regresses multi-word shopper queries",
      "Blue/green shadow reindexing from PostgreSQL with automatic verify-before-swap alias protection",
    ],
    caption:
      "Catalog Taxonomy & Migration War Room — Auditing facet trees, SKU copyField rules, and ESCI benchmark recall (+0.035 nDCG@10) prior to zero-downtime alias cutover.",
    primaryCta: "Test Exact SKU & Facet Parity Live",
    sampleQuery: "B07DK4XR2J",
  },
  {
    id: "cross-lingual-merchandising",
    photoSlug: "story-cross-lingual-retail",
    eyebrow: "For Retail Merchandisers & Multi-Language Storefronts",
    title:
      "Shoppers describe intent in their own language. Your merchandisers still keep final say on every rank.",
    narrative:
      "Keyword-only search returns empty pages when a customer searches in Spanish or describes a quiet bathroom fan without matching catalog nouns. Black-box cloud AI ignores campaign pins. Anvi fuses BM25 with local 384-d ONNX vectors via RRF while enforcing your Wagtail pin, boost, and banner rules.",
    points: [
      "Cross-lingual 384-d multilingual-e5-small ONNX vectors running on CPU (zero external API keys or per-query fees)",
      "Pin-safe MiniLM-L6 neural reranking and Extractive QA Smart Snippets for natural-language questions",
      "Explainable Wagtail Merchandiser Workbench (/workbench/) mounted inside the same FastAPI process",
    ],
    caption:
      "Flagship Home & Lifestyle Showroom — Live tablet verification of cross-lingual Spanish-to-English retrieval, campaign banners, and real-time DocValues stock updates.",
    primaryCta: "Run Cross-Lingual Spanish → English Demo",
    sampleQuery: "ventilador de techo",
  },
];

export const COMPARISON_ROWS: ReadonlyArray<ComparisonRowSpec> = [
  {
    criterion: "Customer Data & Query Privacy",
    endeca: "On-prem, aging Java monolith",
    rentedSaas: "Every shopper query & catalog sent to vendor cloud",
    anvi: "100% inside your VPC · 0 bytes outbound egress",
  },
  {
    criterion: "Semantic & Cross-Lingual Recall",
    endeca: "None — brittle manual synonym lists only",
    rentedSaas: "Metered per-request vector upcharges",
    anvi: "In-process ONNX 384-d RRF + MiniLM rerank (+0.035 nDCG@10)",
  },
  {
    criterion: "Merchandiser Explainability",
    endeca: "Opaque XML / Experience Manager rules",
    rentedSaas: "Black-box neural rank overrides pins",
    anvi: "11-stage per-query waterfall + pin-safe Wagtail Workbench",
  },
  {
    criterion: "Source of Truth & GDPR Erasure",
    endeca: "Index drift across partial baseline updates",
    rentedSaas: "Vendor-locked proprietary index",
    anvi: "PostgreSQL 17 truth · Solr 10 disposable blue/green projection",
  },
  {
    criterion: "Annual Licensing Economics",
    endeca: "Punitive legacy maintenance renewals",
    rentedSaas: "Per-query & per-record fees that triple with traffic",
    anvi: "Predictable self-hosted stack on commodity CPU nodes",
  },
];

export const TIMELINE_STEPS: ReadonlyArray<TimelineStepSpec> = [
  {
    phase: "Step 01 · Day 1",
    title: "Deploy inside your VPC & ingest canonical catalog fragments",
    detail:
      "Point PIM, ERP, and price/stock feeds at PostgreSQL 17. Anvi merges multi-source fragments by precedence and embeds 384-d vectors locally on CPU.",
  },
  {
    phase: "Step 02 · Days 2–3",
    title: "Import Endeca synonyms, redirects, and merchandising rules",
    detail:
      "Load existing equivalence sets, facet policies, and page triggers into the Wagtail Merchandiser Workbench with full atomic audit history.",
  },
  {
    phase: "Step 03 · Days 4–5",
    title: "Replay production query logs & verify nDCG parity",
    detail:
      "Compare lexical baseline, RRF hybrid fusion, and cross-encoder reranking side-by-side on your own queries before exposing a single shopper.",
  },
  {
    phase: "Step 04 · Day 6+",
    title: "Atomic blue/green alias swap & confident go-live",
    detail:
      "Every reindex builds an isolated shadow collection and passes recall gates before flipping the live Solr 10 alias with zero downtime.",
  },
];
