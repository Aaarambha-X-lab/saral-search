"use client";

import React, { useState } from "react";
import {
  ESCI_MEASURED_BENCHMARKS,
  INGESTION_3_LANES,
  PIPELINE_11_SKELETON,
} from "@/modules/search/models/architecture.data";
import { ArchitectureBlueprintsView } from "@/modules/search/views/ArchitectureBlueprintsView";
import { ArchitectureLiveProbeView } from "@/modules/search/views/ArchitectureLiveProbeView";

export interface ArchitectureSpecViewProps {
  readonly onOpenConsole?: () => void;
}

export function ArchitectureSpecView({
  onOpenConsole,
}: ArchitectureSpecViewProps) {
  const [selectedSlot, setSelectedSlot] = useState<string>("retrieve");
  const activeStage =
    PIPELINE_11_SKELETON.find((s) => s.slot === selectedSlot) ??
    PIPELINE_11_SKELETON[0];

  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 pt-20 pb-16 sm:px-6 md:pt-24 md:pb-24">
      <header className="max-w-3xl space-y-2">
        <div className="anvi-eyebrow">
          PostgreSQL 17 Source of Truth · Apache Solr 10 · Local ONNX Runtime
        </div>
        <h1>Principal Architecture, 11-Stage Pipeline &amp; Live API Probe</h1>
        <p className="text-base leading-relaxed">
          Every stage order, capability boundary, and ESCI nDCG@10 claim is
          enforced by automated tests against live PostgreSQL 17 and Apache Solr
          10.0.0 — with zero external cloud dependencies.
        </p>
      </header>

      <ArchitectureBlueprintsView />

      <ArchitectureLiveProbeView />

      {/* Fumadocs-Style Hierarchical 11-Stage Tree & Stage Contract */}
      <section className="anvi-surface-card p-6 sm:p-7">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
          <div>
            <div className="anvi-eyebrow">
              csearch.capability.declare.SKELETON
            </div>
            <h2 className="mt-0.5 text-2xl">
              Interactive 11-Stage Query Lifecycle
            </h2>
          </div>
          {onOpenConsole && (
            <button
              type="button"
              onClick={onOpenConsole}
              className="anvi-btn-secondary min-h-9 cursor-pointer px-3.5 py-1.5 text-xs"
            >
              Test Live in Showroom →
            </button>
          )}
        </div>

        <div className="grid gap-6 lg:grid-cols-[310px_1fr]">
          <nav
            aria-label="11-Stage Query Skeleton"
            className="flex max-h-96 flex-col gap-1.5 overflow-y-auto pr-1"
          >
            {PIPELINE_11_SKELETON.map((st) => {
              const selected = st.slot === activeStage.slot;
              return (
                <button
                  key={st.slot}
                  type="button"
                  onClick={() => setSelectedSlot(st.slot)}
                  className={`flex min-h-12 cursor-pointer items-center justify-between rounded-xl border px-3.5 py-2 text-left transition-colors ${
                    selected
                      ? "anvi-badge-accent"
                      : "border-line bg-canvas hover:bg-elevated"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="anvi-mono text-ink-muted">
                      {st.stepNumber} · {st.slot}
                    </div>
                    <div className="truncate text-xs font-semibold text-ink">
                      {st.title}
                    </div>
                  </div>
                  <span className="ml-2 shrink-0 rounded border border-line bg-surface px-1.5 py-0.5 anvi-mono text-ink-muted">
                    {st.category}
                  </span>
                </button>
              );
            })}
          </nav>

          <div className="rounded-2xl border border-line-strong bg-canvas p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
              <span className="anvi-eyebrow">
                STAGE {activeStage.stepNumber} OF 11 · {activeStage.slot}
              </span>
              <span className="rounded border border-line bg-surface px-2 py-0.5 anvi-mono uppercase text-ink-muted">
                {activeStage.category}
              </span>
            </div>
            <h3 className="mt-3 text-xl">{activeStage.title}</h3>
            <p className="mt-2 text-sm leading-relaxed">{activeStage.detail}</p>

            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              <div className="anvi-surface-card p-4">
                <div className="anvi-eyebrow mb-2">Stage Inputs</div>
                <div className="flex flex-wrap gap-1.5">
                  {activeStage.inputs.map((inp) => (
                    <span
                      key={inp}
                      className="rounded border border-line bg-elevated px-2 py-1 anvi-mono text-ink"
                    >
                      {inp}
                    </span>
                  ))}
                </div>
              </div>
              <div className="anvi-surface-card p-4">
                <div className="anvi-eyebrow mb-2">Stage Outputs</div>
                <div className="flex flex-wrap gap-1.5">
                  {activeStage.outputs.map((out) => (
                    <span
                      key={out}
                      className="anvi-badge-hit px-2 py-1 anvi-mono font-medium"
                    >
                      {out}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Three Multi-Speed Ingestion Lanes */}
      <section className="anvi-surface-card p-6 sm:p-7">
        <div className="anvi-eyebrow">
          PostgreSQL 17 Source of Truth → Disposable Solr 10 Projection
        </div>
        <h2 className="mt-0.5 text-2xl">Three Multi-Speed Ingestion Lanes</h2>
        <div className="mt-5 grid gap-4 md:grid-cols-3">
          {INGESTION_3_LANES.map((lane) => (
            <div
              key={lane.id}
              className="flex flex-col justify-between rounded-xl border border-line bg-canvas p-5"
            >
              <div>
                <div className="anvi-eyebrow">{lane.endpoint}</div>
                <h3 className="mt-1 text-base">{lane.name}</h3>
                <p className="mt-2 text-xs leading-relaxed">{lane.summary}</p>
              </div>
              <div className="mt-4 border-t border-line pt-2.5 anvi-mono font-semibold text-hit">
                ✓ {lane.guarantee}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Empirical ESCI Benchmarks Table */}
      <section className="anvi-surface-card p-6 sm:p-7">
        <div className="anvi-eyebrow">
          Amazon ESCI Human Judgements (4,998 Products · 5,482 Judgements)
        </div>
        <h2 className="mt-0.5 text-2xl">
          Empirical Retrieval &amp; Reranking Benchmarks
        </h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[540px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-line bg-elevated anvi-mono uppercase text-ink-muted">
                <th className="py-3 px-4">Configuration</th>
                <th className="py-3 px-4">nDCG@10</th>
                <th className="py-3 px-4">Recall@50</th>
                <th className="py-3 px-4">Measured Finding</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {ESCI_MEASURED_BENCHMARKS.map((row) => (
                <tr key={row.configuration}>
                  <td className="py-3 px-4 font-semibold text-ink">
                    {row.configuration}
                  </td>
                  <td className="py-3 px-4 anvi-mono font-bold text-accent">
                    {row.ndcg10}
                  </td>
                  <td className="py-3 px-4 anvi-mono text-ink">
                    {row.recall50}
                  </td>
                  <td className="py-3 px-4 text-xs text-ink-secondary">
                    {row.verdict}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
