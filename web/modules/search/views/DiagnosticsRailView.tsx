"use client";

import React from "react";
import type { SearchDiagDto } from "@/modules/search/models/search.model";

export interface DiagnosticsRailViewProps {
  readonly diag: SearchDiagDto | null;
  readonly queryId: string | null;
}

export function DiagnosticsRailView({
  diag,
  queryId,
}: DiagnosticsRailViewProps) {
  const stages = diag?.stages ?? [];
  const maxMs = Math.max(1, ...stages.map((s) => s.ms || 0));
  const notesEntries = Object.entries(diag?.notes ?? {});

  return (
    <aside
      aria-label="Live Pipeline Diagnostics"
      className="anvi-surface-card space-y-5 p-4"
    >
      <div className="border-b border-line pb-3">
        <div className="anvi-eyebrow">Rank X-Ray Waterfall</div>
        {queryId && (
          <div className="mt-1 truncate anvi-mono text-ink-muted">
            query_id: {queryId.slice(0, 16)}…
          </div>
        )}
      </div>

      <div className="space-y-2.5">
        {stages.length === 0 && (
          <div className="anvi-mono text-ink-muted">
            Execute a query to inspect per-stage timings.
          </div>
        )}
        {stages.map((st) => {
          const pct = Math.min(100, Math.max(4, (st.ms / maxMs) * 100));
          return (
            <div key={st.name}>
              <div className="mb-1 flex items-center justify-between anvi-mono text-ink">
                <span>{st.name}</span>
                <span className="text-ink-muted">{st.ms.toFixed(2)}ms</span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-elevated">
                <div
                  className="h-full rounded-full bg-accent"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>

      <div className="border-t border-line pt-4">
        <div className="anvi-eyebrow mb-2">Merchandising Rules Fired</div>
        <div className="flex flex-wrap gap-1.5">
          {(diag?.rules_fired ?? []).length === 0 ? (
            <span className="anvi-mono text-ink-muted">
              none matched (organic RRF order)
            </span>
          ) : (
            diag?.rules_fired.map((r) => (
              <span
                key={r}
                className="anvi-badge-accent px-2 py-0.5 anvi-mono font-medium"
              >
                {r}
              </span>
            ))
          )}
        </div>
      </div>

      <div className="border-t border-line pt-4">
        <div className="anvi-eyebrow mb-2">Pipeline Notes</div>
        <div className="space-y-1.5 anvi-mono">
          {notesEntries.length === 0 && (
            <div className="text-ink-muted">none</div>
          )}
          {notesEntries.slice(0, 10).map(([k, v]) => (
            <div
              key={k}
              className="flex items-start justify-between gap-2 border-b border-dashed border-line pb-1"
            >
              <span className="text-ink-muted">{k}</span>
              <span className="max-w-36 truncate text-right text-ink">
                {typeof v === "object" ? JSON.stringify(v) : String(v)}
              </span>
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
}
