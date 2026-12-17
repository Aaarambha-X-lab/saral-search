"use client";

import React, { useState } from "react";
import type { SearchDiagDto } from "@/modules/search/models/search.model";
import { hydrateSkeletonTimings } from "@/modules/search/services/search.service";

export interface PipelineStripViewProps {
  readonly diag: SearchDiagDto | null;
  readonly elapsedMs: number;
  readonly totalHits: number;
  readonly collectionName: string;
}

export function PipelineStripView({
  diag,
  elapsedMs,
  totalHits,
  collectionName,
}: PipelineStripViewProps) {
  const [selectedSlot, setSelectedSlot] = useState<string | null>(null);
  const stages = hydrateSkeletonTimings(diag?.stages ?? []);
  const activeStage = stages.find((s) => s.slot === selectedSlot) ?? null;

  return (
    <section
      aria-label="11-Stage Query Execution Telemetry"
      className="border-b bg-[var(--anvi-bg)] px-4 py-3.5 sm:px-6"
    >
      <div className="mx-auto max-w-7xl">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-mono text-xs font-semibold uppercase tracking-wide">
            <span className="h-2 w-2 rounded-full bg-emerald-400" />
            <span>11-Stage Execution Skeleton (Solr 10 + ONNX)</span>
          </div>
          <div className="flex flex-wrap gap-3 font-mono text-xs text-[var(--anvi-ink-3)]">
            <span>
              Round-Trip:{" "}
              <strong className="text-indigo-400">
                {diag ? `${elapsedMs}ms` : "—"}
              </strong>
            </span>
            <span>
              Hits:{" "}
              <strong className="text-indigo-400">
                {diag ? totalHits.toLocaleString() : "—"}
              </strong>
            </span>
            <span>
              Collection:{" "}
              <strong className="text-emerald-400">{collectionName}</strong>
            </span>
          </div>
        </div>

        <div className="flex gap-2 overflow-x-auto pb-1 lg:grid lg:grid-cols-11 lg:overflow-visible">
          {stages.map((st) => {
            const isSelected = st.slot === selectedSlot;
            return (
              <button
                key={st.slot}
                type="button"
                onClick={() =>
                  setSelectedSlot(isSelected ? null : st.slot)
                }
                className={`flex min-h-16 min-w-32 shrink-0 flex-col justify-between rounded-xl border p-2.5 text-left transition lg:min-w-0 ${
                  isSelected
                    ? "border-indigo-500 bg-indigo-500/15"
                    : st.ran
                      ? "bg-[var(--anvi-surface)] hover:border-indigo-500/50"
                      : "bg-[var(--anvi-sunk)] opacity-65"
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-mono text-xs opacity-65">
                    {st.stepNumber}
                  </span>
                  <span
                    className={`rounded px-1.5 py-0.5 font-mono text-xs font-medium ${
                      st.ran
                        ? "bg-emerald-500/15 text-emerald-400"
                        : "text-[var(--anvi-ink-3)]"
                    }`}
                  >
                    {st.ms !== null ? `${st.ms.toFixed(1)}ms` : "off"}
                  </span>
                </div>
                <div className="mt-1 truncate text-xs font-semibold text-[var(--anvi-ink)]">
                  {st.slot}
                </div>
              </button>
            );
          })}
        </div>

        {activeStage && (
          <div className="mt-3 rounded-xl border border-indigo-500/40 bg-[var(--anvi-surface)] p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="font-mono text-xs font-semibold uppercase text-indigo-400">
                  Stage {activeStage.stepNumber} of 11 · {activeStage.slot} (
                  {activeStage.category})
                </div>
                <div className="mt-0.5 text-sm font-semibold">
                  {activeStage.title}
                </div>
                <p className="mt-1 text-xs leading-relaxed text-[var(--anvi-ink-2)]">
                  {activeStage.detail}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedSlot(null)}
                aria-label="Close stage inspector"
                className="min-h-10 min-w-10 rounded-lg border font-mono text-xs"
              >
                ✕
              </button>
            </div>
            {diag && (
              <div className="mt-3 flex flex-wrap gap-3 border-t pt-2.5 font-mono text-xs text-[var(--anvi-ink-3)]">
                <span>
                  Measured:{" "}
                  <strong className="text-emerald-400">
                    {activeStage.ms !== null
                      ? `${activeStage.ms.toFixed(2)} ms`
                      : "capability omitted"}
                  </strong>
                </span>
                <span>
                  Rules Fired:{" "}
                  <strong>
                    {diag.rules_fired.length > 0
                      ? diag.rules_fired.join(", ")
                      : "none"}
                  </strong>
                </span>
                <span>
                  Effective Caps:{" "}
                  <strong>
                    {diag.capabilities?.effective.join(", ") || "core"}
                  </strong>
                </span>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
