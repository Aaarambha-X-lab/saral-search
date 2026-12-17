"use client";

import React from "react";
import { DEMO_SHOWCASE_QUERIES } from "@/modules/search/models/architecture.data";
import {
  SearchMatchMode,
  type SearchMatchModeType,
  SearchSortOption,
  type SearchSortOptionType,
} from "@/modules/search/models/search.model";
import type { useAnviSearch } from "@/modules/search/hooks/useAnviSearch";

export interface SearchToolbarViewProps {
  readonly search: ReturnType<typeof useAnviSearch>;
  readonly mobileFacetsOpen: boolean;
  readonly onToggleMobileFacets: () => void;
  readonly xrayOpen: boolean;
  readonly onToggleXray: () => void;
}

export function SearchToolbarView({
  search,
  mobileFacetsOpen,
  onToggleMobileFacets,
  xrayOpen,
  onToggleXray,
}: SearchToolbarViewProps) {
  return (
    <section className="border-b border-line bg-surface pt-24 pb-5 md:pt-28">
      <div className="mx-auto max-w-7xl space-y-4 px-4 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <div className="anvi-eyebrow">
              Live Commerce Showroom · 4,998-Product ESCI Catalog
            </div>
            <h1 className="mt-0.5 text-2xl sm:text-3xl">
              Search, filter, and inspect every rank in real time
            </h1>
          </div>

          <button
            type="button"
            onClick={onToggleXray}
            className={`min-h-10 cursor-pointer rounded-xl border px-3.5 py-1.5 text-xs font-semibold transition-colors ${
              xrayOpen
                ? "anvi-badge-accent"
                : "border-line-strong bg-canvas text-ink-secondary hover:bg-elevated"
            }`}
          >
            {xrayOpen ? "● Rank X-Ray On" : "○ Inspect Rank X-Ray"}
          </button>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            search.setPage(0);
            void search.executeSearch(search.query, 0);
          }}
          className="relative flex flex-col gap-2.5 sm:flex-row"
        >
          <div className="relative flex-1">
            <input
              id="q"
              type="search"
              value={search.query}
              onChange={(e) => search.requestSuggestions(e.target.value)}
              placeholder="Search products, Spanish queries, or exact SKUs (e.g. B07DK4XR2J)..."
              aria-label="Search catalog"
              className="anvi-input min-h-12 w-full px-4 font-medium"
            />
            {search.suggestions.length > 0 && (
              <div className="anvi-surface-card absolute top-full right-0 left-0 z-40 mt-1.5 p-1.5">
                {search.suggestions.map((item) => (
                  <button
                    key={`${item.text}-${item.doc_id}`}
                    type="button"
                    onClick={() => {
                      search.setQuery(item.text);
                      search.setSuggestions([]);
                      search.setPage(0);
                      void search.executeSearch(item.text, 0);
                    }}
                    className="flex min-h-11 w-full cursor-pointer items-center justify-between rounded-lg px-3 text-left text-sm text-ink hover:bg-elevated"
                  >
                    <span className="truncate">{item.text}</span>
                    {item.doc_id && (
                      <span className="ml-2 shrink-0 rounded border border-line bg-canvas px-1.5 py-0.5 anvi-mono text-ink-muted">
                        {item.doc_id.split("!").pop()}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>
          <button
            id="go"
            type="submit"
            className="anvi-btn-primary min-h-12 cursor-pointer px-7"
          >
            Search Catalog
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-1.5">
          <span className="anvi-eyebrow mr-1">Try:</span>
          {DEMO_SHOWCASE_QUERIES.map((p) => {
            const active = search.query.trim() === p.query;
            return (
              <button
                key={p.query}
                type="button"
                onClick={() => {
                  search.setQuery(p.query);
                  search.setPage(0);
                  void search.executeSearch(p.query, 0);
                }}
                className={`min-h-8 cursor-pointer rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                  active
                    ? "anvi-badge-accent font-semibold"
                    : "border-line-strong bg-canvas text-ink-secondary hover:bg-elevated hover:text-ink"
                }`}
              >
                {p.query}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2.5 border-t border-line pt-3 text-xs">
          <label className="flex items-center gap-1.5 anvi-mono text-ink-muted">
            <span>MATCH</span>
            <select
              value={search.matchMode}
              onChange={(e) =>
                search.setMatchMode(e.target.value as SearchMatchModeType)
              }
              className="min-h-9 rounded-lg border border-line-strong bg-canvas py-1 pr-8 pl-2.5 anvi-mono text-ink"
            >
              <option value={SearchMatchMode.ALL_PARTIAL}>all_partial</option>
              <option value={SearchMatchMode.ALL}>all</option>
              <option value={SearchMatchMode.ANY}>any</option>
              <option value={SearchMatchMode.PARTIAL}>partial</option>
            </select>
          </label>

          <label className="flex items-center gap-1.5 anvi-mono text-ink-muted">
            <span>SORT</span>
            <select
              value={search.sort}
              onChange={(e) =>
                search.setSort(e.target.value as SearchSortOptionType)
              }
              className="min-h-9 rounded-lg border border-line-strong bg-canvas py-1 pr-8 pl-2.5 anvi-mono text-ink"
            >
              <option value={SearchSortOption.RELEVANCE}>RRF Relevance</option>
              <option value={SearchSortOption.PRICE_ASC}>
                Price: Low → High
              </option>
              <option value={SearchSortOption.PRICE_DESC}>
                Price: High → Low
              </option>
              <option value={SearchSortOption.TITLE_ASC}>Title: A → Z</option>
            </select>
          </label>

          <button
            type="button"
            onClick={() => search.setSemantic((v) => !v)}
            className={`min-h-9 cursor-pointer rounded-lg border px-3 anvi-mono font-medium transition-colors ${
              search.semantic
                ? "anvi-badge-accent"
                : "border-line bg-canvas text-ink-muted"
            }`}
          >
            384-d Vector: {search.semantic ? "ON" : "OFF"}
          </button>

          <button
            type="button"
            onClick={() => search.setRerank((v) => !v)}
            className={`min-h-9 cursor-pointer rounded-lg border px-3 anvi-mono font-medium transition-colors ${
              search.rerank
                ? "anvi-badge-hit"
                : "border-line bg-canvas text-ink-muted"
            }`}
          >
            MiniLM Rerank: {search.rerank ? "ON" : "OFF"}
          </button>

          <button
            type="button"
            onClick={onToggleMobileFacets}
            className="anvi-btn-secondary ml-auto min-h-9 px-3 py-1 text-xs lg:hidden"
          >
            {mobileFacetsOpen ? "Hide Filters" : "Filters"}
          </button>
        </div>
      </div>
    </section>
  );
}
