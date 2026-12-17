"use client";

import React, { useState } from "react";
import {
  AsyncViewStatus,
  type AsyncViewStatusType,
  type SearchLayoutSlotDto,
  type SearchProductHitDto,
  type SmartSnippetDto,
} from "@/modules/search/models/search.model";
import { extractSkuFromDocId } from "@/modules/search/services/search.service";
import { ProductCardView } from "@/modules/search/views/ProductCardView";

export interface ProductResultsViewProps {
  readonly status: AsyncViewStatusType;
  readonly errorMessage: string;
  readonly hits: ReadonlyArray<SearchProductHitDto>;
  readonly total: number;
  readonly page: number;
  readonly pageSize: number;
  readonly query: string;
  readonly elapsedMs: number;
  readonly didYouMean: string | null;
  readonly smartSnippet: SmartSnippetDto | null;
  readonly promoBanners: ReadonlyArray<SearchLayoutSlotDto>;
  readonly onRetry: () => void;
  readonly onClearFilters: () => void;
  readonly onApplySuggestion: (suggestion: string) => void;
  readonly onPageChange: (nextPage: number) => void;
}

export function ProductResultsView({
  status,
  errorMessage,
  hits,
  total,
  page,
  pageSize,
  query,
  elapsedMs,
  didYouMean,
  smartSnippet,
  promoBanners,
  onRetry,
  onClearFilters,
  onApplySuggestion,
  onPageChange,
}: ProductResultsViewProps) {
  const [inspectedDoc, setInspectedDoc] = useState<SearchProductHitDto | null>(null);
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const startRank = total > 0 ? page * pageSize + 1 : 0;
  const endRank = Math.min(total, (page + 1) * pageSize);

  return (
    <div className="min-w-0 flex-1">
      {didYouMean && (
        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-indigo-500/40 bg-indigo-500/10 px-4 py-2.5 text-sm">
          <span>Did you mean:</span>
          <button
            type="button"
            onClick={() => onApplySuggestion(didYouMean)}
            className="min-h-9 rounded-lg bg-indigo-500 px-3 font-mono text-xs font-semibold text-gray-950"
          >
            {didYouMean}
          </button>
        </div>
      )}

      {smartSnippet && (
        <div className="mb-4 rounded-2xl border border-emerald-500/40 bg-emerald-500/10 p-4">
          <div className="mb-1 flex items-center justify-between gap-2 font-mono text-xs font-semibold text-emerald-400">
            <span>⚡ EXTRACTIVE QA SMART SNIPPET (IN-VPC)</span>
            <span>Source: {extractSkuFromDocId(smartSnippet.doc_id)}</span>
          </div>
          <p className="text-sm leading-relaxed text-[var(--anvi-ink)]">
            {smartSnippet.answer}
          </p>
        </div>
      )}

      {promoBanners.map((banner, idx) => (
        <div
          key={`${banner.slot}-${idx}`}
          className="mb-4 rounded-2xl border border-indigo-500/40 bg-indigo-500/10 p-4 sm:p-5"
        >
          <div className="font-mono text-xs font-semibold uppercase text-indigo-400">
            {banner.payload?.badge || `MERCHANDISING RULE · ${banner.slot}`}
          </div>
          <div className="mt-1 font-nacelle text-lg font-semibold">
            {banner.payload?.headline || "Curated Merchandising Campaign"}
          </div>
          {banner.payload?.subline && (
            <p className="mt-0.5 text-sm text-[var(--anvi-ink-2)]">
              {banner.payload.subline}
            </p>
          )}
        </div>
      ))}

      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm font-semibold">
          {status === AsyncViewStatus.LOADING
            ? "Executing hybrid BM25 + 384-d vector retrieval..."
            : `Showing ${startRank}–${endRank} of ${total.toLocaleString()} results for "${query}"`}
        </div>
        {status === AsyncViewStatus.READY && (
          <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 font-mono text-xs font-semibold text-emerald-400">
            ⏱ {elapsedMs}ms
          </span>
        )}
      </div>

      {status === AsyncViewStatus.LOADING && (
        <div className="grid gap-4 sm:grid-cols-2">
          {[0, 1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-44 animate-pulse rounded-2xl border bg-[var(--anvi-surface)]"
            />
          ))}
        </div>
      )}

      {status === AsyncViewStatus.ERROR && (
        <div role="alert" className="rounded-2xl border border-red-500/40 bg-red-500/10 p-6 text-center">
          <div className="font-nacelle text-lg font-semibold text-red-400">Search Request Failed</div>
          <p className="mt-1 text-sm text-[var(--anvi-ink-2)]">{errorMessage}</p>
          <button type="button" onClick={onRetry} className="mt-4 min-h-11 rounded-lg bg-indigo-500 px-5 text-sm font-semibold text-gray-950">
            Retry Search
          </button>
        </div>
      )}

      {status === AsyncViewStatus.EMPTY && (
        <div className="rounded-2xl border bg-[var(--anvi-surface)] p-8 text-center">
          <div className="font-nacelle text-lg font-semibold">Zero Matching Documents</div>
          <p className="mt-1 text-sm text-[var(--anvi-ink-3)]">
            No products matched your query and facet constraints.
          </p>
          <button
            type="button"
            onClick={onClearFilters}
            className="mt-4 min-h-11 rounded-lg border px-4 text-sm font-medium hover:border-indigo-500"
          >
            Reset Active Filters
          </button>
        </div>
      )}

      {status === AsyncViewStatus.READY && (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            {hits.map((hit) => (
              <ProductCardView
                key={hit.doc_id}
                hit={hit}
                onInspect={setInspectedDoc}
              />
            ))}
          </div>

          {totalPages > 1 && (
            <div className="mt-6 flex items-center justify-center gap-3 border-t pt-5">
              <button type="button" disabled={page === 0} onClick={() => onPageChange(page - 1)} className="min-h-11 rounded-lg border bg-[var(--anvi-surface)] px-4 text-sm font-medium disabled:opacity-40">← Prev</button>
              <span className="font-mono text-xs text-[var(--anvi-ink-2)]">Page {page + 1} of {totalPages}</span>
              <button type="button" disabled={page >= totalPages - 1} onClick={() => onPageChange(page + 1)} className="min-h-11 rounded-lg border bg-[var(--anvi-surface)] px-4 text-sm font-medium disabled:opacity-40">Next →</button>
            </div>
          )}
        </>
      )}

      {inspectedDoc && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
          onClick={() => setInspectedDoc(null)}
        >
          <div
            className="max-h-[82dvh] w-full max-w-2xl overflow-hidden rounded-2xl border bg-[var(--anvi-surface)] p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between border-b pb-3">
              <span className="font-mono text-sm font-semibold">
                {inspectedDoc.doc_id}
              </span>
              <button
                type="button"
                onClick={() => setInspectedDoc(null)}
                className="min-h-10 min-w-10 rounded-lg border font-mono text-xs"
              >
                ✕
              </button>
            </div>
            <pre className="max-h-[60dvh] overflow-auto rounded-xl border bg-[var(--anvi-sunk)] p-4 font-mono text-xs leading-relaxed">
              {JSON.stringify(inspectedDoc, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
