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
}

export function SearchToolbarView({
  search,
  mobileFacetsOpen,
  onToggleMobileFacets,
}: SearchToolbarViewProps) {
  return (
    <section className="border-b bg-[var(--anvi-surface)] px-4 py-4 sm:px-6">
      <div className="mx-auto max-w-7xl space-y-3">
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
                className="min-h-12 w-full rounded-xl border bg-[var(--anvi-bg)] px-4 text-base font-medium focus:border-indigo-500 focus:outline-none"
              />
            {search.suggestions.length > 0 && (
              <div className="absolute left-0 right-0 top-full z-40 mt-1.5 rounded-xl border bg-[var(--anvi-surface)] p-1.5 shadow-2xl">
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
                    className="flex min-h-11 w-full items-center justify-between rounded-lg px-3 text-left text-sm hover:bg-indigo-500/15"
                  >
                    <span className="truncate">{item.text}</span>
                    {item.doc_id && (
                      <span className="ml-2 shrink-0 rounded border px-1.5 py-0.5 font-mono text-xs opacity-70">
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
            className="min-h-12 rounded-xl bg-indigo-500 px-7 font-nacelle text-sm font-semibold uppercase tracking-wider text-gray-950 shadow-sm hover:brightness-110"
          >
            Search
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 font-mono text-xs font-semibold uppercase text-indigo-400">
            Prompts:
          </span>
          {DEMO_SHOWCASE_QUERIES.map((p) => (
            <button
              key={p.query}
              type="button"
              onClick={() => {
                search.setQuery(p.query);
                search.setPage(0);
                void search.executeSearch(p.query, 0);
              }}
              className="min-h-9 rounded-lg border bg-[var(--anvi-sunk)] px-3 text-xs font-medium transition hover:border-indigo-500"
            >
              {p.query}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-1 text-xs">
          <label className="flex items-center gap-1.5 font-mono">
            <span className="opacity-70">MATCH</span>
            <select
              value={search.matchMode}
              onChange={(e) =>
                search.setMatchMode(e.target.value as SearchMatchModeType)
              }
              className="min-h-10 rounded-lg border bg-[var(--anvi-sunk)] px-2.5 py-1 font-mono text-xs"
            >
              <option value={SearchMatchMode.ALL_PARTIAL}>all_partial</option>
              <option value={SearchMatchMode.ALL}>all</option>
              <option value={SearchMatchMode.ANY}>any</option>
              <option value={SearchMatchMode.PARTIAL}>partial</option>
            </select>
          </label>

          <label className="flex items-center gap-1.5 font-mono">
            <span className="opacity-70">SORT</span>
            <select
              value={search.sort}
              onChange={(e) =>
                search.setSort(e.target.value as SearchSortOptionType)
              }
              className="min-h-10 rounded-lg border bg-[var(--anvi-sunk)] px-2.5 py-1 font-mono text-xs"
            >
              <option value={SearchSortOption.RELEVANCE}>RRF Relevance</option>
              <option value={SearchSortOption.PRICE_ASC}>Price: Low → High</option>
              <option value={SearchSortOption.PRICE_DESC}>Price: High → Low</option>
              <option value={SearchSortOption.TITLE_ASC}>Title: A → Z</option>
            </select>
          </label>

          <button
            type="button"
            onClick={() => search.setSemantic((v) => !v)}
            className={`min-h-10 rounded-lg border px-3 font-mono text-xs font-medium ${
              search.semantic
                ? "border-indigo-500/60 bg-indigo-500/15 text-indigo-400"
                : "bg-[var(--anvi-sunk)] opacity-75"
            }`}
          >
            384-d Vector: {search.semantic ? "ON" : "OFF"}
          </button>

          <button
            type="button"
            onClick={() => search.setRerank((v) => !v)}
            className={`min-h-10 rounded-lg border px-3 font-mono text-xs font-medium ${
              search.rerank
                ? "border-emerald-500/60 bg-emerald-500/15 text-emerald-400"
                : "bg-[var(--anvi-sunk)] opacity-75"
            }`}
          >
            MiniLM Rerank: {search.rerank ? "ON" : "OFF"}
          </button>

          <button
            type="button"
            onClick={onToggleMobileFacets}
            className="ml-auto min-h-10 rounded-lg border bg-[var(--anvi-sunk)] px-3 font-mono text-xs font-semibold lg:hidden"
          >
            {mobileFacetsOpen ? "Hide Filters" : "Filters & Facets"}
          </button>
        </div>
      </div>
    </section>
  );
}
