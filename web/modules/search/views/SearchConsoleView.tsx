"use client";

import React, { useEffect, useState } from "react";
import {
  extractBrandFacets,
  extractColorFacets,
  extractMainProductHits,
  extractPromoBanners,
  extractSmartSnippet,
} from "@/modules/search/services/search.service";
import { DiagnosticsRailView } from "@/modules/search/views/DiagnosticsRailView";
import { FacetSidebarView } from "@/modules/search/views/FacetSidebarView";
import { PipelineStripView } from "@/modules/search/views/PipelineStripView";
import { ProductResultsView } from "@/modules/search/views/ProductResultsView";
import { SearchToolbarView } from "@/modules/search/views/SearchToolbarView";
import type { useAnviSearch } from "@/modules/search/hooks/useAnviSearch";

export interface SearchConsoleViewProps {
  readonly search: ReturnType<typeof useAnviSearch>;
  readonly isActive?: boolean;
}

export function SearchConsoleView({ search, isActive = true }: SearchConsoleViewProps) {
  const [mobileFacetsOpen, setMobileFacetsOpen] = useState<boolean>(false);

  useEffect(() => {
    if (isActive && search.status === "IDLE") {
      void search.executeSearch();
    }
  }, [isActive, search.status, search.executeSearch]);

  useEffect(() => {
    if (search.status !== "IDLE") {
      void search.executeSearch();
    }
  }, [
    search.siteId,
    search.matchMode,
    search.sort,
    search.semantic,
    search.rerank,
    search.profile,
    search.page,
    search.filters,
  ]);

  const hits = extractMainProductHits(search.response);
  const brands = extractBrandFacets(search.response);
  const colors = extractColorFacets(search.response);
  const snippet = extractSmartSnippet(search.response);
  const promos = extractPromoBanners(search.response);

  return (
    <div>
      <SearchToolbarView
        search={search}
        mobileFacetsOpen={mobileFacetsOpen}
        onToggleMobileFacets={() => setMobileFacetsOpen((v) => !v)}
      />

      <PipelineStripView
        diag={search.response?.diag ?? null}
        elapsedMs={search.elapsedMs}
        totalHits={search.response?.total ?? 0}
        collectionName={search.health?.collection || "catalog_live"}
      />

      <div className="mx-auto grid max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:grid-cols-[260px_1fr] xl:grid-cols-[260px_1fr_290px]">
        <div className={`${mobileFacetsOpen ? "block" : "hidden"} lg:block`}>
          <FacetSidebarView
            brands={brands}
            colors={colors}
            filters={search.filters}
            onToggleBrand={search.toggleBrandFilter}
            onSelectPriceRange={search.setPriceRangeFilter}
            onClearAll={search.clearAllFilters}
          />
        </div>

        <ProductResultsView
          status={search.status}
          errorMessage={search.errorMessage}
          hits={hits}
          total={search.response?.total ?? 0}
          page={search.page}
          pageSize={search.pageSize}
          query={search.query}
          elapsedMs={search.elapsedMs}
          didYouMean={search.response?.did_you_mean ?? null}
          smartSnippet={snippet}
          promoBanners={promos}
          onRetry={() => void search.executeSearch()}
          onClearFilters={search.clearAllFilters}
          onApplySuggestion={(sug) => {
            search.setQuery(sug);
            search.setPage(0);
            void search.executeSearch(sug, 0);
          }}
          onPageChange={(next) => search.setPage(next)}
        />

        <div className="hidden xl:block">
          <DiagnosticsRailView
            diag={search.response?.diag ?? null}
            queryId={search.response?.query_id ?? null}
          />
        </div>
      </div>
    </div>
  );
}
