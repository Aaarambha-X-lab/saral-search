"use client";

import React, { useState } from "react";
import type {
  FacetValueDto,
  SearchFilterState,
} from "@/modules/search/models/search.model";

export interface FacetSidebarViewProps {
  readonly brands: ReadonlyArray<FacetValueDto>;
  readonly colors: ReadonlyArray<FacetValueDto>;
  readonly filters: SearchFilterState;
  readonly onToggleBrand: (brand: string) => void;
  readonly onSelectPriceRange: (range: readonly [number, number] | null) => void;
  readonly onClearAll: () => void;
}

const PRICE_BUCKETS: ReadonlyArray<{
  readonly label: string;
  readonly range: readonly [number, number];
}> = [
  { label: "Under $25", range: [0, 25] },
  { label: "$25 to $50", range: [25, 50] },
  { label: "$50 to $150", range: [50, 150] },
  { label: "$150 & Above", range: [150, 9999] },
];

export function FacetSidebarView({
  brands,
  colors,
  filters,
  onToggleBrand,
  onSelectPriceRange,
  onClearAll,
}: FacetSidebarViewProps) {
  const [brandFilter, setBrandFilter] = useState<string>("");
  const [showAllBrands, setShowAllBrands] = useState<boolean>(false);

  const visibleBrands = brands.filter((b) =>
    b.value.toLowerCase().includes(brandFilter.trim().toLowerCase()),
  );
  const displayedBrands = showAllBrands
    ? visibleBrands
    : visibleBrands.slice(0, 8);
  const hasActive =
    filters.brands.length > 0 ||
    filters.priceRange !== null ||
    filters.availability !== null;

  return (
    <aside
      aria-label="Guided Navigation Facets"
      className="anvi-surface-card space-y-6 p-4"
    >
      <div className="flex items-center justify-between border-b border-line pb-3">
        <span className="anvi-eyebrow">Refine Catalog</span>
        {hasActive && (
          <button
            type="button"
            onClick={onClearAll}
            className="min-h-8 cursor-pointer anvi-mono font-semibold text-danger underline"
          >
            Clear All
          </button>
        )}
      </div>

      <div>
        <div className="mb-2 text-xs font-bold uppercase tracking-wide text-ink">
          Price Range
        </div>
        <div className="space-y-1">
          {PRICE_BUCKETS.map((b) => {
            const isActive =
              filters.priceRange?.[0] === b.range[0] &&
              filters.priceRange?.[1] === b.range[1];
            return (
              <button
                key={b.label}
                type="button"
                onClick={() => onSelectPriceRange(isActive ? null : b.range)}
                className={`flex min-h-10 w-full cursor-pointer items-center justify-between rounded-lg px-3 text-left text-xs font-medium transition-colors ${
                  isActive
                    ? "anvi-badge-accent font-semibold"
                    : "text-ink-secondary hover:bg-elevated hover:text-ink"
                }`}
              >
                <span>{b.label}</span>
                <span className="anvi-mono">{isActive ? "✓" : ""}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <div className="mb-2 text-xs font-bold uppercase tracking-wide text-ink">
          Brand ({brands.length})
        </div>
        <input
          type="text"
          value={brandFilter}
          onChange={(e) => setBrandFilter(e.target.value)}
          placeholder="Filter brands..."
          className="anvi-input mb-2 min-h-9 w-full px-3 py-1.5 text-xs"
        />
        <div className="max-h-56 space-y-1 overflow-y-auto pr-1">
          {displayedBrands.length === 0 && (
            <div className="py-2 anvi-mono text-ink-muted">
              No brands in current set
            </div>
          )}
          {displayedBrands.map((b) => {
            const selected = filters.brands.includes(b.value);
            return (
              <button
                key={b.value}
                type="button"
                onClick={() => onToggleBrand(b.value)}
                className={`flex min-h-10 w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2.5 text-left text-xs transition-colors ${
                  selected
                    ? "anvi-badge-accent font-semibold"
                    : "text-ink-secondary hover:bg-elevated hover:text-ink"
                }`}
              >
                <span className="truncate">{b.value}</span>
                <span className="rounded border border-line bg-canvas px-1.5 py-0.5 anvi-mono text-ink-muted">
                  {b.count}
                </span>
              </button>
            );
          })}
        </div>
        {visibleBrands.length > 8 && (
          <button
            type="button"
            onClick={() => setShowAllBrands((v) => !v)}
            className="mt-2 min-h-9 cursor-pointer anvi-mono font-semibold text-accent hover:underline"
          >
            {showAllBrands
              ? "Show fewer"
              : `Show all (${visibleBrands.length})`}
          </button>
        )}
      </div>

      {colors.length > 0 && (
        <div>
          <div className="mb-2 text-xs font-bold uppercase tracking-wide text-ink">
            Finish &amp; Color
          </div>
          <div className="flex flex-wrap gap-1.5">
            {colors.slice(0, 10).map((c) => (
              <span
                key={c.value}
                className="rounded-md border border-line bg-elevated px-2 py-1 anvi-mono text-ink-secondary"
              >
                {c.value} ({c.count})
              </span>
            ))}
          </div>
        </div>
      )}
    </aside>
  );
}
