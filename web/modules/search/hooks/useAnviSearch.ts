"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AsyncViewStatus,
  type AsyncViewStatusType,
  type HealthProbeDto,
  type SearchFilterState,
  SearchMatchMode,
  type SearchMatchModeType,
  type SearchResponseDto,
  SearchSortOption,
  type SearchSortOptionType,
  type SuggestItemDto,
} from "@/modules/search/models/search.model";
import {
  fetchClusterHealth,
  fetchSuggestions,
  postSearchQuery,
} from "@/modules/search/repositories/search.repository";
import { buildSearchRequestPayload } from "@/modules/search/services/search.service";

const EMPTY_FILTERS: SearchFilterState = {
  brands: [],
  priceRange: null,
  availability: null,
};

export function useAnviSearch() {
  const [query, setQuery] = useState("ceiling fan");
  const [siteId, setSiteId] = useState("US");
  const [matchMode, setMatchMode] = useState<SearchMatchModeType>(SearchMatchMode.ALL_PARTIAL);
  const [sort, setSort] = useState<SearchSortOptionType>(SearchSortOption.RELEVANCE);
  const [semantic, setSemantic] = useState(true);
  const [rerank, setRerank] = useState(false);
  const [profile, setProfile] = useState("");
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(20);
  const [filters, setFilters] = useState<SearchFilterState>(EMPTY_FILTERS);
  const [apiKey, setApiKey] = useState("");

  const [status, setStatus] = useState<AsyncViewStatusType>(AsyncViewStatus.IDLE);
  const [errorMessage, setErrorMessage] = useState("");
  const [response, setResponse] = useState<SearchResponseDto | null>(null);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [suggestions, setSuggestions] = useState<ReadonlyArray<SuggestItemDto>>([]);
  const [health, setHealth] = useState<HealthProbeDto | null>(null);
  const [healthError, setHealthError] = useState("");

  const executeSearch = useCallback(
    async (overrideQuery?: string, overridePage?: number) => {
      const targetQuery = (overrideQuery ?? query).trim();
      if (!targetQuery) return;
      const targetPage = overridePage ?? page;
      setStatus(AsyncViewStatus.LOADING);
      setErrorMessage("");
      setSuggestions([]);

      const t0 = performance.now();
      try {
        const payload = buildSearchRequestPayload({
          q: targetQuery,
          siteId,
          matchMode,
          sort,
          semantic,
          rerank,
          profile,
          page: targetPage,
          pageSize,
          filters,
        });
        const data = await postSearchQuery(payload, apiKey);
        const dt = Math.round(performance.now() - t0);
        setElapsedMs(dt);
        setResponse(data);
        setStatus(data.total > 0 ? AsyncViewStatus.READY : AsyncViewStatus.EMPTY);
      } catch (err) {
        setErrorMessage(err instanceof Error ? err.message : "Search execution failed");
        setStatus(AsyncViewStatus.ERROR);
      }
    },
    [query, page, siteId, matchMode, sort, semantic, rerank, profile, pageSize, filters, apiKey],
  );

  const requestSuggestions = useCallback(
    (nextQuery: string) => {
      setQuery(nextQuery);
      if (nextQuery.trim().length < 2) {
        setSuggestions([]);
        return;
      }
      const timer = setTimeout(async () => {
        try {
          const items = await fetchSuggestions(nextQuery, siteId, apiKey);
          setSuggestions(items);
        } catch {
          setSuggestions([]);
        }
      }, 150);
      return () => clearTimeout(timer);
    },
    [siteId, apiKey],
  );

  const toggleBrandFilter = useCallback((brand: string) => {
    setPage(0);
    setFilters((prev) => ({
      ...prev,
      brands: prev.brands.includes(brand)
        ? prev.brands.filter((b) => b !== brand)
        : [...prev.brands, brand],
    }));
  }, []);

  const setPriceRangeFilter = useCallback((range: readonly [number, number] | null) => {
    setPage(0);
    setFilters((prev) => ({ ...prev, priceRange: range }));
  }, []);

  const clearAllFilters = useCallback(() => {
    setPage(0);
    setFilters(EMPTY_FILTERS);
  }, []);

  const refreshHealth = useCallback(async () => {
    setHealthError("");
    try {
      setHealth(await fetchClusterHealth());
    } catch (err) {
      setHealthError(err instanceof Error ? err.message : "Health probe failed");
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
  }, [refreshHealth]);

  return {
    query,
    setQuery,
    siteId,
    setSiteId,
    matchMode,
    setMatchMode,
    sort,
    setSort,
    semantic,
    setSemantic,
    rerank,
    setRerank,
    profile,
    setProfile,
    page,
    setPage,
    pageSize,
    setPageSize,
    filters,
    apiKey,
    setApiKey,
    status,
    errorMessage,
    response,
    elapsedMs,
    suggestions,
    setSuggestions,
    health,
    healthError,
    executeSearch,
    requestSuggestions,
    toggleBrandFilter,
    setPriceRangeFilter,
    clearAllFilters,
    refreshHealth,
  };
}
