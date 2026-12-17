"use client";

import React from "react";
import Spotlight from "@/components/spotlight";
import { DEMO_SHOWCASE_QUERIES } from "@/modules/search/models/architecture.data";

export interface OverviewHeroViewProps {
  readonly onLaunchQuery: (query: string) => void;
  readonly onOpenConsole: () => void;
  readonly onOpenArchitecture: () => void;
}

const KPI_CARDS = [
  {
    value: "Solr 10",
    label: "Hybrid BM25 + 384-d HNSW",
    sub: "EDisMax lexical precision fused with local ONNX e5-small via RRF (k=60).",
  },
  {
    value: "+0.035",
    label: "Measured ESCI nDCG@10 Gain",
    sub: "0.527 lexical → 0.537 RRF → 0.569 with MiniLM-L6 cross-encoder.",
  },
  {
    value: "0%",
    label: "External Data Exfiltration",
    sub: "100% air-gapped in-VPC runtime, self-hosted fonts, zero third-party AI calls.",
  },
  {
    value: "11 Stages",
    label: "Capability-Resolved Pipeline",
    sub: "Per-tenant skeleton with atomic Postgres source-of-truth & blue/green reindex.",
  },
] as const;

const PILLARS = [
  {
    num: "PILLAR 01",
    title: "Endeca Migration Parity + Measured RRF",
    body: "Drop-in match modes (all_partial default), sort stacks, guided navigation, DNE, and dedicated identifier lookup without regressing multi-word queries.",
    tags: ["Apache Solr 10", "EDisMax", "RRF k=60", "SKU copyField"],
  },
  {
    num: "PILLAR 02",
    title: "Cross-Lingual Semantic & Neural Reranking",
    body: "Spanish or regional queries match English SKUs via 384-d multilingual-e5-small ONNX vectors (158 docs/s on CPU), topped by opt-in MiniLM-L6 reranking.",
    tags: ["ONNX Runtime CPU", "Cross-Lingual", "Pin-Safe Rerank", "Smart Snippets"],
  },
  {
    num: "PILLAR 03",
    title: "Explainable Wagtail Merchandiser Workbench",
    body: "Mounted in the same FastAPI process at /workbench/: inspect why a page trigger won, author Lego cartridges, pin SKUs, and audit every write atomically.",
    tags: ["Wagtail Shell", "Depth-Before-Breadth", "Atomic Audit Trail", "A/B Router"],
  },
  {
    num: "PILLAR 04",
    title: "Postgres Source of Truth & Crypto-Shredding",
    body: "Solr is a disposable projection rebuilt via verify-before-swap aliases. Behavioral signals stay in partitioned Postgres tables with GDPR/DPDP ledger erasure.",
    tags: ["PostgreSQL 17", "Blue/Green Swap", "GDPR Erasure", "Bearer Tenancy"],
  },
] as const;

export function OverviewHeroView({
  onLaunchQuery,
  onOpenConsole,
  onOpenArchitecture,
}: OverviewHeroViewProps) {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 md:py-16">
      <section className="pb-12 text-center md:pb-16">
        <div className="mb-5 inline-flex items-center gap-2.5 rounded-full border border-indigo-500/35 bg-indigo-500/10 px-4 py-1.5 font-mono text-xs font-medium text-indigo-400">
          <span className="h-2 w-2 rounded-full bg-emerald-400" />
          <span>ENDECA MIGRATION INSTRUMENT · APACHE SOLR 10 + ONNX</span>
        </div>

        <h1
          className="animate-[gradient_6s_linear_infinite] bg-[linear-gradient(to_right,var(--anvi-ink),var(--color-indigo-300),var(--anvi-ink),var(--color-indigo-400),var(--anvi-ink))] bg-[length:200%_auto] bg-clip-text pb-4 font-nacelle font-semibold text-transparent"
          style={{ fontSize: "clamp(2rem, 1.35rem + 3vw, 3.5rem)", lineHeight: 1.08 }}
        >
          In-VPC Hybrid Commerce Search That Explains Every Rank
        </h1>

        <p className="mx-auto mb-8 max-w-3xl text-base leading-relaxed text-[var(--anvi-ink-2)] sm:text-lg">
          Move off legacy Oracle Endeca with measured nDCG parity, cross-lingual
          ONNX vector retrieval, extractive Smart Snippets, and an explainable
          merchandiser workbench — with PostgreSQL as your single source of truth.
        </p>

        <div className="flex flex-col justify-center gap-3 sm:flex-row">
          <button
            type="button"
            onClick={onOpenConsole}
            className="btn min-h-12 bg-linear-to-t from-indigo-600 to-indigo-500 px-6 font-semibold text-gray-950 shadow-md hover:brightness-110"
          >
            ⚡ Launch Live Search Console →
          </button>
          <button
            type="button"
            onClick={onOpenArchitecture}
            className="btn min-h-12 border bg-[var(--anvi-surface)] px-6 font-medium text-[var(--anvi-ink)] hover:border-indigo-500/60"
          >
            🏗️ Inspect 11-Stage Pipeline →
          </button>
          <a
            href="/workbench/"
            className="btn min-h-12 border bg-[var(--anvi-surface)] px-6 font-medium text-[var(--anvi-ink)] hover:border-indigo-500/60"
          >
            🎛️ Merchandiser Workbench ↗
          </a>
        </div>
      </section>

      <Spotlight className="group mb-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {KPI_CARDS.map((kpi) => (
          <div
            key={kpi.label}
            className="relative overflow-hidden rounded-2xl border bg-[var(--anvi-surface)] p-5 shadow-sm transition hover:border-indigo-500/50"
          >
            <div className="font-serif text-3xl font-normal text-indigo-400">
              {kpi.value}
            </div>
            <div className="mt-2 text-sm font-semibold text-[var(--anvi-ink)]">
              {kpi.label}
            </div>
            <p className="mt-1 text-xs leading-relaxed text-[var(--anvi-ink-3)]">
              {kpi.sub}
            </p>
          </div>
        ))}
      </Spotlight>

      <section className="mb-14 rounded-2xl border bg-[var(--anvi-surface)] p-5 shadow-sm sm:p-8">
        <div className="mb-6 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <div className="font-mono text-xs font-semibold uppercase tracking-wider text-indigo-400">
              Live ESCI 4,998-Product Corpus
            </div>
            <h2 className="mt-1 font-nacelle text-2xl font-semibold">
              Test Real Hybrid, Cross-Lingual &amp; SKU Queries
            </h2>
          </div>
          <button
            type="button"
            onClick={onOpenConsole}
            className="btn-sm min-h-11 rounded-lg bg-indigo-500 px-4 font-semibold text-gray-950"
          >
            Open Full Console →
          </button>
        </div>

        <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-3">
          {DEMO_SHOWCASE_QUERIES.map((item) => (
            <button
              key={item.query}
              type="button"
              onClick={() => onLaunchQuery(item.query)}
              className="flex min-h-28 flex-col justify-between rounded-xl border bg-[var(--anvi-sunk)] p-4 text-left transition hover:-translate-y-0.5 hover:border-indigo-500/60"
            >
              <div>
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="font-mono text-xs font-semibold text-indigo-400">
                    {item.badge}
                  </span>
                  <span className="font-mono text-xs opacity-60">Run →</span>
                </div>
                <div className="font-mono text-sm font-semibold text-[var(--anvi-ink)]">
                  &ldquo;{item.query}&rdquo;
                </div>
                <p className="mt-1 text-xs leading-relaxed text-[var(--anvi-ink-3)]">
                  {item.desc}
                </p>
              </div>
            </button>
          ))}
        </div>
      </section>

      <section>
        <div className="mb-8 text-center">
          <div className="font-mono text-xs font-semibold uppercase tracking-wider text-indigo-400">
            Verified Engineering Architecture
          </div>
          <h2 className="mt-1 font-nacelle text-2xl font-semibold sm:text-3xl">
            Four Sovereign Pillars of Anvi Search
          </h2>
        </div>
        <div className="grid gap-5 md:grid-cols-2">
          {PILLARS.map((p) => (
            <div
              key={p.num}
              className="flex flex-col justify-between rounded-2xl border bg-[var(--anvi-surface)] p-6"
            >
              <div>
                <div className="font-mono text-xs font-semibold text-indigo-400">
                  {p.num}
                </div>
                <h3 className="mt-1.5 font-nacelle text-lg font-semibold">
                  {p.title}
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-[var(--anvi-ink-2)]">
                  {p.body}
                </p>
              </div>
              <div className="mt-4 flex flex-wrap gap-2">
                {p.tags.map((tag) => (
                  <span
                    key={tag}
                    className="rounded-md border bg-[var(--anvi-sunk)] px-2.5 py-1 font-mono text-xs text-[var(--anvi-ink-3)]"
                  >
                    {tag}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
