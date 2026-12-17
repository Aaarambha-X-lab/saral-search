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
      className="space-y-6 rounded-2xl border bg-[var(--anvi-surface)] p-4"
    >
      <div className="flex items-center justify-between border-b pb-3">
        <span className="font-mono text-xs font-semibold uppercase tracking-wider text-indigo-400">
          Guided Navigation
        </span>
        {hasActive && (
          <button
            type="button"
            onClick={onClearAll}
            className="min-h-8 font-mono text-xs text-red-400 underline"
          >
            Clear All
          </button>
        )}
      </div>

      <div>
        <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--anvi-ink-2)]">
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
                onClick={() =>
                  onSelectPriceRange(isActive ? null : b.range)
                }
                className={`flex min-h-10 w-full items-center justify-between rounded-lg px-2.5 text-left text-xs font-medium transition ${
                  isActive
                    ? "border border-indigo-500/50 bg-indigo-500/15 text-indigo-400"
                    : "hover:bg-[var(--anvi-sunk)]"
                }`}
              >
                <span>{b.label}</span>
                <span className="font-mono text-xs">{isActive ? "✓" : ""}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--anvi-ink-2)]">
          Brand ({brands.length})
        </div>
        <input
          type="text"
          value={brandFilter}
          onChange={(e) => setBrandFilter(e.target.value)}
          placeholder="Filter brands..."
          className="mb-2 min-h-10 w-full rounded-lg border bg-[var(--anvi-sunk)] px-3 text-xs"
        />
        <div className="max-h-56 space-y-1 overflow-y-auto pr-1">
          {displayedBrands.length === 0 && (
            <div className="py-2 font-mono text-xs text-[var(--anvi-ink-3)]">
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
                className={`flex min-h-10 w-full items-center justify-between gap-2 rounded-lg px-2.5 text-left text-xs transition ${
                  selected
                    ? "border border-indigo-500/50 bg-indigo-500/15 font-semibold text-indigo-400"
                    : "hover:bg-[var(--anvi-sunk)]"
                }`}
              >
                <span className="truncate">{b.value}</span>
                <span className="rounded border bg-[var(--anvi-bg)] px-1.5 py-0.5 font-mono text-xs">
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
            className="mt-2 min-h-9 font-mono text-xs font-semibold text-indigo-400"
          >
            {showAllBrands
              ? "Show fewer"
              : `Show all (${visibleBrands.length})`}
          </button>
        )}
      </div>

      {colors.length > 0 && (
        <div>
          <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--anvi-ink-2)]">
            Indexed Finish / Color
          </div>
          <div className="flex flex-wrap gap-1.5">
            {colors.slice(0, 10).map((c) => (
              <span
                key={c.value}
                className="rounded-md border bg-[var(--anvi-sunk)] px-2 py-1 font-mono text-xs"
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
