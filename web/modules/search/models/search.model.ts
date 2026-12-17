export const AsyncViewStatus = {
  IDLE: "IDLE",
  LOADING: "LOADING",
  READY: "READY",
  EMPTY: "EMPTY",
  ERROR: "ERROR",
} as const;

export type AsyncViewStatusType =
  (typeof AsyncViewStatus)[keyof typeof AsyncViewStatus];

export const AnviTabId = {
  OVERVIEW: "overview",
  CONSOLE: "console",
  ARCHITECTURE: "architecture",
} as const;

export type AnviTabIdType = (typeof AnviTabId)[keyof typeof AnviTabId];

export const SearchMatchMode = {
  ALL_PARTIAL: "all_partial",
  ALL: "all",
  ANY: "any",
  PARTIAL: "partial",
} as const;

export type SearchMatchModeType =
  (typeof SearchMatchMode)[keyof typeof SearchMatchMode];

export const SearchSortOption = {
  RELEVANCE: "relevance",
  PRICE_ASC: "price_asc",
  PRICE_DESC: "price_desc",
  TITLE_ASC: "title_asc",
} as const;

export type SearchSortOptionType =
  (typeof SearchSortOption)[keyof typeof SearchSortOption];

export interface SearchProductHitDto {
  readonly doc_id: string;
  readonly score: number;
  readonly title?: string;
  readonly brand?: string;
  readonly price?: number;
  readonly list_price?: number;
  readonly currency?: string;
  readonly image?: string;
  readonly availability?: string;
  readonly color?: string;
  readonly category?: string;
}

export interface SmartSnippetDto {
  readonly answer: string;
  readonly doc_id: string;
  readonly score: number;
}

export interface SearchLayoutSlotDto {
  readonly slot: string;
  readonly type: string;
  readonly results?: ReadonlyArray<SearchProductHitDto>;
  readonly total?: number;
  readonly rule_id?: string;
  readonly payload?: Readonly<Record<string, string>>;
  readonly snippet?: SmartSnippetDto;
}

export interface FacetValueDto {
  readonly value: string;
  readonly count: number;
}

export interface RefinementDimensionDto {
  readonly dimension: string;
  readonly label?: string;
  readonly values: ReadonlyArray<FacetValueDto>;
}

export interface PipelineStageTimingDto {
  readonly name: string;
  readonly ms: number;
  readonly error?: string | null;
}

export interface SearchDiagDto {
  readonly tenant: string;
  readonly stages: ReadonlyArray<PipelineStageTimingDto>;
  readonly rules_fired: ReadonlyArray<string>;
  readonly notes: Readonly<Record<string, unknown>>;
  readonly capabilities?: {
    readonly effective: ReadonlyArray<string>;
    readonly suppressed: ReadonlyArray<{ readonly name: string; readonly reason: string }>;
  };
}

export interface SearchResponseDto {
  readonly query_id: string;
  readonly total: number;
  readonly layout: ReadonlyArray<SearchLayoutSlotDto>;
  readonly refinements: ReadonlyArray<RefinementDimensionDto>;
  readonly did_you_mean: string | null;
  readonly redirect: string | null;
  readonly diag: SearchDiagDto;
}

export interface SuggestItemDto {
  readonly text: string;
  readonly doc_id: string | null;
}

export interface HealthProbeDto {
  readonly postgres: boolean;
  readonly solr: boolean;
  readonly semantic: boolean;
  readonly collection: string;
  readonly missing_tables: ReadonlyArray<string>;
}

export interface SearchFilterState {
  readonly brands: ReadonlyArray<string>;
  readonly priceRange: readonly [number, number] | null;
  readonly availability: string | null;
}

export interface SearchQueryOptions {
  readonly q: string;
  readonly siteId: string;
  readonly matchMode: SearchMatchModeType;
  readonly sort: SearchSortOptionType;
  readonly semantic: boolean;
  readonly rerank: boolean;
  readonly profile: string;
  readonly page: number;
  readonly pageSize: number;
  readonly filters: SearchFilterState;
}
