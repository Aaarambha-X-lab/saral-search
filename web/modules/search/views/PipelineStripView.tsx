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
      className="border-b border-line bg-elevated px-4 py-3 sm:px-6"
    >
      <div className="mx-auto max-w-7xl">
        <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 anvi-mono font-semibold uppercase tracking-wide text-ink">
            <span className="h-2 w-2 rounded-full bg-hit" />
            <span>11-Stage Execution Trace</span>
          </div>
          <div className="flex flex-wrap gap-3 anvi-mono text-ink-muted">
            <span>
              Latency:{" "}
              <strong className="text-ink">
                {diag ? `${elapsedMs}ms` : "—"}
              </strong>
            </span>
            <span>
              Matched:{" "}
              <strong className="text-ink">
                {diag ? totalHits.toLocaleString() : "—"}
              </strong>
            </span>
            <span>
              Alias: <strong className="text-hit">{collectionName}</strong>
            </span>
          </div>
        </div>

        <div className="flex gap-1.5 overflow-x-auto pb-1 lg:grid lg:grid-cols-11 lg:overflow-visible">
          {stages.map((st) => {
            const isSelected = st.slot === selectedSlot;
            return (
              <button
                key={st.slot}
                type="button"
                onClick={() => setSelectedSlot(isSelected ? null : st.slot)}
                className={`flex min-h-14 min-w-28 shrink-0 cursor-pointer flex-col justify-between rounded-xl border p-2 text-left transition-colors lg:min-w-0 ${
                  isSelected
                    ? "anvi-badge-accent"
                    : st.ran
                      ? "border-line bg-surface hover:border-line-strong"
                      : "border-line bg-canvas text-ink-muted"
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="anvi-mono text-ink-muted">
                    {st.stepNumber}
                  </span>
                  <span
                    className={`px-1.5 py-0.5 anvi-mono font-medium ${
                      st.ran ? "anvi-badge-hit" : "text-ink-muted"
                    }`}
                  >
                    {st.ms !== null ? `${st.ms.toFixed(1)}ms` : "off"}
                  </span>
                </div>
                <div className="mt-1 truncate text-xs font-semibold text-ink">
                  {st.slot}
                </div>
              </button>
            );
          })}
        </div>

        {activeStage && (
          <div className="anvi-surface-card mt-3 p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="anvi-eyebrow">
                  Stage {activeStage.stepNumber} of 11 · {activeStage.slot} (
                  {activeStage.category})
                </div>
                <div className="mt-0.5 font-display text-sm font-bold text-ink">
                  {activeStage.title}
                </div>
                <p className="mt-1 text-xs leading-relaxed">
                  {activeStage.detail}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedSlot(null)}
                aria-label="Close stage inspector"
                className="anvi-btn-secondary min-h-9 min-w-9 px-2.5 anvi-mono"
              >
                ✕
              </button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
