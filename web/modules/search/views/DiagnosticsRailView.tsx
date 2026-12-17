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
      className="space-y-5 rounded-2xl border bg-[var(--anvi-surface)] p-4"
    >
      <div className="border-b pb-3">
        <div className="font-mono text-xs font-semibold uppercase tracking-wider text-indigo-400">
          Stage Waterfall
        </div>
        {queryId && (
          <div className="mt-1 truncate font-mono text-xs text-[var(--anvi-ink-3)]">
            query_id: {queryId.slice(0, 16)}…
          </div>
        )}
      </div>

      <div className="space-y-2.5">
        {stages.length === 0 && (
          <div className="font-mono text-xs text-[var(--anvi-ink-3)]">
            Execute a query to inspect per-stage timings.
          </div>
        )}
        {stages.map((st) => {
          const pct = Math.min(100, Math.max(4, (st.ms / maxMs) * 100));
          return (
            <div key={st.name}>
              <div className="mb-1 flex items-center justify-between font-mono text-xs">
                <span>{st.name}</span>
                <span className="text-[var(--anvi-ink-3)]">
                  {st.ms.toFixed(2)}ms
                </span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-[var(--anvi-sunk)]">
                <div
                  className="h-full rounded-full bg-indigo-500"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>

      <div className="border-t pt-4">
        <div className="mb-2 font-mono text-xs font-semibold uppercase tracking-wider text-[var(--anvi-ink-3)]">
          Rules Fired
        </div>
        <div className="flex flex-wrap gap-1.5">
          {(diag?.rules_fired ?? []).length === 0 ? (
            <span className="font-mono text-xs text-[var(--anvi-ink-3)]">
              none matched
            </span>
          ) : (
            diag?.rules_fired.map((r) => (
              <span
                key={r}
                className="rounded border border-indigo-500/40 bg-indigo-500/10 px-2 py-0.5 font-mono text-xs text-indigo-400"
              >
                {r}
              </span>
            ))
          )}
        </div>
      </div>

      <div className="border-t pt-4">
        <div className="mb-2 font-mono text-xs font-semibold uppercase tracking-wider text-[var(--anvi-ink-3)]">
          Diagnostic Notes
        </div>
        <div className="space-y-1.5 font-mono text-xs">
          {notesEntries.length === 0 && (
            <div className="text-[var(--anvi-ink-3)]">none</div>
          )}
          {notesEntries.slice(0, 10).map(([k, v]) => (
            <div
              key={k}
              className="flex items-start justify-between gap-2 border-b border-dashed pb-1"
            >
              <span className="text-[var(--anvi-ink-3)]">{k}</span>
              <span className="max-w-36 truncate text-right">
                {typeof v === "object" ? JSON.stringify(v) : String(v)}
              </span>
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
}
