"use client";

import React, { useState } from "react";
import {
  ESCI_MEASURED_BENCHMARKS,
  INGESTION_3_LANES,
  PIPELINE_11_SKELETON,
} from "@/modules/search/models/architecture.data";

export function ArchitectureSpecView() {
  const [selectedSlot, setSelectedSlot] = useState<string>("retrieve");
  const activeStage =
    PIPELINE_11_SKELETON.find((s) => s.slot === selectedSlot) ??
    PIPELINE_11_SKELETON[0];

  return (
    <div className="mx-auto max-w-6xl space-y-10 px-4 py-10 sm:px-6">
      <header className="text-center">
        <div className="font-mono text-xs font-semibold uppercase tracking-wider text-indigo-400">
          Verified System Topology
        </div>
        <h1 className="mt-1 font-nacelle text-3xl font-semibold sm:text-4xl">
          11-Stage Pipeline, 3 Ingestion Lanes &amp; ESCI Benchmarks
        </h1>
        <p className="mx-auto mt-2 max-w-2xl text-sm leading-relaxed text-[var(--anvi-ink-2)]">
          Every stage order, capability boundary, and nDCG@10 claim is enforced
          by automated tests against live PostgreSQL 17 and Apache Solr 10.0.0.
        </p>
      </header>

      <section className="rounded-2xl border bg-[var(--anvi-surface)] p-5 sm:p-7">
        <div className="mb-5">
          <div className="font-mono text-xs font-semibold uppercase text-indigo-400">
            csearch.capability.declare.SKELETON
          </div>
          <h2 className="mt-1 font-nacelle text-2xl font-semibold">
            Interactive 11-Stage Query Lifecycle
          </h2>
        </div>

        <div className="grid gap-5 lg:grid-cols-[320px_1fr]">
          <div className="flex max-h-96 flex-col gap-1.5 overflow-y-auto pr-1">
            {PIPELINE_11_SKELETON.map((st) => {
              const selected = st.slot === activeStage.slot;
              return (
                <button
                  key={st.slot}
                  type="button"
                  onClick={() => setSelectedSlot(st.slot)}
                  className={`flex min-h-12 items-center justify-between rounded-xl border px-3.5 py-2 text-left transition ${
                    selected
                      ? "border-indigo-500 bg-indigo-500/15"
                      : "bg-[var(--anvi-sunk)] hover:border-indigo-500/40"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="font-mono text-xs text-indigo-400">
                      {st.stepNumber} · {st.slot}
                    </div>
                    <div className="truncate text-xs font-medium">
                      {st.title}
                    </div>
                  </div>
                  <span className="ml-2 shrink-0 rounded border px-1.5 py-0.5 font-mono text-xs opacity-75">
                    {st.category}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="rounded-2xl border border-indigo-500/35 bg-[var(--anvi-bg)] p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-3">
              <span className="font-mono text-xs font-bold uppercase text-indigo-400">
                STAGE {activeStage.stepNumber} OF 11 · {activeStage.slot}
              </span>
              <span className="rounded border px-2 py-0.5 font-mono text-xs uppercase">
                {activeStage.category}
              </span>
            </div>
            <h3 className="mt-3 font-nacelle text-xl font-semibold">
              {activeStage.title}
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-[var(--anvi-ink-2)]">
              {activeStage.detail}
            </p>

            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              <div className="rounded-xl border bg-[var(--anvi-surface)] p-3.5">
                <div className="mb-2 font-mono text-xs font-semibold uppercase text-[var(--anvi-ink-3)]">
                  Inputs
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {activeStage.inputs.map((inp) => (
                    <span
                      key={inp}
                      className="rounded border bg-[var(--anvi-sunk)] px-2 py-1 font-mono text-xs"
                    >
                      {inp}
                    </span>
                  ))}
                </div>
              </div>
              <div className="rounded-xl border bg-[var(--anvi-surface)] p-3.5">
                <div className="mb-2 font-mono text-xs font-semibold uppercase text-[var(--anvi-ink-3)]">
                  Outputs
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {activeStage.outputs.map((out) => (
                    <span
                      key={out}
                      className="rounded border bg-[var(--anvi-sunk)] px-2 py-1 font-mono text-xs text-emerald-400"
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

      <section className="rounded-2xl border bg-[var(--anvi-surface)] p-5 sm:p-7">
        <div className="font-mono text-xs font-semibold uppercase text-indigo-400">
          Postgres Source of Truth → Solr 10 Projection
        </div>
        <h2 className="mt-1 font-nacelle text-2xl font-semibold">
          Three Multi-Speed Ingestion Lanes
        </h2>
        <div className="mt-5 grid gap-4 md:grid-cols-3">
          {INGESTION_3_LANES.map((lane) => (
            <div
              key={lane.id}
              className="flex flex-col justify-between rounded-xl border bg-[var(--anvi-sunk)] p-4"
            >
              <div>
                <div className="font-mono text-xs font-semibold text-indigo-400">
                  {lane.endpoint}
                </div>
                <h3 className="mt-1 text-base font-semibold">{lane.name}</h3>
                <p className="mt-2 text-xs leading-relaxed text-[var(--anvi-ink-2)]">
                  {lane.summary}
                </p>
              </div>
              <div className="mt-4 border-t pt-2.5 font-mono text-xs text-emerald-400">
                ✓ {lane.guarantee}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-2xl border bg-[var(--anvi-surface)] p-5 sm:p-7">
        <div className="font-mono text-xs font-semibold uppercase text-indigo-400">
          Amazon ESCI Human Judgements (4,998 Products · 5,482 Judgements)
        </div>
        <h2 className="mt-1 font-nacelle text-2xl font-semibold">
          Empirical Retrieval &amp; Reranking Benchmarks
        </h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[540px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b font-mono text-xs uppercase text-[var(--anvi-ink-3)]">
                <th className="py-2.5 pr-4">Configuration</th>
                <th className="py-2.5 pr-4">nDCG@10</th>
                <th className="py-2.5 pr-4">Recall@50</th>
                <th className="py-2.5">Measured Finding</th>
              </tr>
            </thead>
            <tbody>
              {ESCI_MEASURED_BENCHMARKS.map((row) => (
                <tr key={row.configuration} className="border-b last:border-0">
                  <td className="py-3 pr-4 font-medium">{row.configuration}</td>
                  <td className="py-3 pr-4 font-mono font-semibold text-indigo-400">
                    {row.ndcg10}
                  </td>
                  <td className="py-3 pr-4 font-mono">{row.recall50}</td>
                  <td className="py-3 text-xs text-[var(--anvi-ink-2)]">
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
