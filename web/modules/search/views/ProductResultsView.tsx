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
import { ProductQuickViewModal } from "@/modules/search/views/ProductQuickViewModal";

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
  readonly xrayOpen: boolean;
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
  xrayOpen,
  onRetry,
  onClearFilters,
  onApplySuggestion,
  onPageChange,
}: ProductResultsViewProps) {
  const [inspectedDoc, setInspectedDoc] = useState<SearchProductHitDto | null>(
    null,
  );
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const startRank = total > 0 ? page * pageSize + 1 : 0;
  const endRank = Math.min(total, (page + 1) * pageSize);

  return (
    <div className="min-w-0 flex-1">
      {didYouMean && (
        <div className="anvi-badge-accent mb-4 flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
          <span>Did you mean:</span>
          <button
            type="button"
            onClick={() => onApplySuggestion(didYouMean)}
            className="anvi-btn-primary min-h-8 cursor-pointer px-3 py-1 anvi-mono"
          >
            {didYouMean}
          </button>
        </div>
      )}

      {smartSnippet && (
        <div className="anvi-badge-hit mb-4 p-4">
          <div className="mb-1 flex items-center justify-between gap-2 anvi-mono font-semibold">
            <span>EXTRACTIVE QA SMART SNIPPET (IN-VPC)</span>
            <span>Source: {extractSkuFromDocId(smartSnippet.doc_id)}</span>
          </div>
          <p className="text-sm leading-relaxed text-ink">
            {smartSnippet.answer}
          </p>
        </div>
      )}

      {promoBanners.map((banner, idx) => (
        <div
          key={`${banner.slot}-${idx}`}
          className="anvi-badge-accent mb-4 p-4 sm:p-5"
        >
          <div className="anvi-eyebrow">
            {banner.payload?.badge || `MERCHANDISING CAMPAIGN · ${banner.slot}`}
          </div>
          <div className="mt-1 font-display text-lg font-bold text-ink">
            {banner.payload?.headline || "Curated Merchandising Campaign"}
          </div>
          {banner.payload?.subline && (
            <p className="mt-0.5 text-sm text-ink-secondary">
              {banner.payload.subline}
            </p>
          )}
        </div>
      ))}

      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm font-semibold text-ink">
          {status === AsyncViewStatus.LOADING
            ? "Executing hybrid BM25 + 384-d vector retrieval..."
            : `Showing ${startRank}–${endRank} of ${total.toLocaleString()} products for “${query}”`}
        </div>
        {status === AsyncViewStatus.READY && (
          <span className="anvi-badge-hit px-2.5 py-1 anvi-mono font-semibold">
            {elapsedMs}ms round-trip
          </span>
        )}
      </div>

      {status === AsyncViewStatus.LOADING && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((n) => (
            <div key={n} className="anvi-surface-card h-72 animate-pulse" />
          ))}
        </div>
      )}

      {status === AsyncViewStatus.ERROR && (
        <div
          role="alert"
          className="anvi-badge-danger rounded-2xl p-6 text-center"
        >
          <div className="font-display text-lg font-bold">
            Search Request Failed
          </div>
          <p className="mt-1 text-sm">{errorMessage}</p>
          <button
            type="button"
            onClick={onRetry}
            className="anvi-btn-primary mt-4 min-h-11 cursor-pointer px-5"
          >
            Retry Search
          </button>
        </div>
      )}

      {status === AsyncViewStatus.EMPTY && (
        <div className="anvi-surface-card p-8 text-center">
          <div className="font-display text-lg font-bold text-ink">
            Zero Matching Products
          </div>
          <p className="mt-1 text-sm text-ink-muted">
            No products matched your query and active facet refinements.
          </p>
          <button
            type="button"
            onClick={onClearFilters}
            className="anvi-btn-secondary mt-4 min-h-11 cursor-pointer px-4"
          >
            Reset Active Filters
          </button>
        </div>
      )}

      {status === AsyncViewStatus.READY && (
        <>
          <div
            className={`grid gap-4 sm:grid-cols-2 ${
              xrayOpen ? "xl:grid-cols-2" : "lg:grid-cols-3"
            }`}
          >
            {hits.map((hit, idx) => (
              <ProductCardView
                key={hit.doc_id}
                hit={hit}
                rankIndex={page * pageSize + idx}
                xrayOpen={xrayOpen}
                onInspect={setInspectedDoc}
              />
            ))}
          </div>

          {totalPages > 1 && (
            <div className="mt-6 flex items-center justify-center gap-3 border-t border-line pt-5">
              <button
                type="button"
                disabled={page === 0}
                onClick={() => onPageChange(page - 1)}
                className="anvi-btn-secondary min-h-10 cursor-pointer px-4 disabled:opacity-40"
              >
                ← Previous
              </button>
              <span className="anvi-mono text-ink-secondary">
                Page {page + 1} of {totalPages}
              </span>
              <button
                type="button"
                disabled={page >= totalPages - 1}
                onClick={() => onPageChange(page + 1)}
                className="anvi-btn-secondary min-h-10 cursor-pointer px-4 disabled:opacity-40"
              >
                Next →
              </button>
            </div>
          )}
        </>
      )}

      {inspectedDoc && (
        <ProductQuickViewModal
          doc={inspectedDoc}
          onClose={() => setInspectedDoc(null)}
        />
      )}
    </div>
  );
}
