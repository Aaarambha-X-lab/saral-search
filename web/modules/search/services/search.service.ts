import { PIPELINE_11_SKELETON } from "@/modules/search/models/architecture.data";
import {
  type FacetValueDto,
  type PipelineStageTimingDto,
  type SearchLayoutSlotDto,
  type SearchProductHitDto,
  type SearchQueryOptions,
  type SearchResponseDto,
  SearchSortOption,
  type SmartSnippetDto,
} from "@/modules/search/models/search.model";

export interface HydratedStageNode {
  readonly slot: string;
  readonly stepNumber: string;
  readonly title: string;
  readonly summary: string;
  readonly category: "core" | "capability";
  readonly detail: string;
  readonly ms: number | null;
  readonly ran: boolean;
}

export function buildSearchRequestPayload(
  options: SearchQueryOptions,
): Record<string, unknown> {
  const filters: Record<string, string> = {};
  if (options.filters.brands.length > 0) {
    filters.brand_exact = options.filters.brands.join(",");
  }
  if (options.filters.availability) {
    filters.availability_s = options.filters.availability;
  }
  if (options.filters.priceRange) {
    const [lo, hi] = options.filters.priceRange;
    filters.price_flt_f_default = `[${lo} TO ${hi}]`;
  }

  const sortStack: Array<Record<string, string>> = [];
  if (options.sort === SearchSortOption.PRICE_ASC) {
    sortStack.push({
      module: "static",
      field: "price_flt_f_default",
      direction: "asc",
    });
  } else if (options.sort === SearchSortOption.PRICE_DESC) {
    sortStack.push({
      module: "static",
      field: "price_flt_f_default",
      direction: "desc",
    });
  } else if (options.sort === SearchSortOption.TITLE_ASC) {
    sortStack.push({
      module: "static",
      field: "title_en",
      direction: "asc",
    });
  }

  return {
    q: options.q.trim(),
    site_id: options.siteId,
    match_mode: options.matchMode,
    rows: options.pageSize,
    start: options.page * options.pageSize,
    semantic: options.semantic,
    rerank: options.rerank,
    profile: options.profile || null,
    facet_fields: [
      "brand_exact",
      "attr_s_color",
      "availability_s",
      "price_flt_f_default",
    ],
    filters,
    sort_stack: sortStack,
  };
}

export function extractMainProductHits(
  response: SearchResponseDto | null,
): ReadonlyArray<SearchProductHitDto> {
  if (!response) return [];
  const mainSlot = response.layout.find((s) => s.slot === "main");
  return mainSlot?.results ?? [];
}

export function extractSmartSnippet(
  response: SearchResponseDto | null,
): SmartSnippetDto | null {
  if (!response) return null;
  const slot = response.layout.find((s) => s.type === "smart_snippet");
  return slot?.snippet ?? null;
}

export function extractPromoBanners(
  response: SearchResponseDto | null,
): ReadonlyArray<SearchLayoutSlotDto> {
  if (!response) return [];
  return response.layout.filter(
    (s) =>
      s.type !== "smart_snippet" &&
      (s.slot === "top" || s.slot === "above_results" || s.slot === "banner"),
  );
}

export function extractBrandFacets(
  response: SearchResponseDto | null,
): ReadonlyArray<FacetValueDto> {
  if (!response) return [];
  const brandDim = response.refinements.find(
    (r) => r.dimension === "brand_exact",
  );
  return brandDim?.values ?? [];
}

export function extractColorFacets(
  response: SearchResponseDto | null,
): ReadonlyArray<FacetValueDto> {
  if (!response) return [];
  const colorDim = response.refinements.find(
    (r) => r.dimension === "attr_s_color",
  );
  return colorDim?.values ?? [];
}

export function hydrateSkeletonTimings(
  stages: ReadonlyArray<PipelineStageTimingDto>,
): ReadonlyArray<HydratedStageNode> {
  const timingMap = new Map<string, number>();
  for (const st of stages) {
    timingMap.set(st.name, st.ms);
  }
  return PIPELINE_11_SKELETON.map((spec) => {
    const ms = timingMap.get(spec.slot);
    return {
      slot: spec.slot,
      stepNumber: spec.stepNumber,
      title: spec.title,
      summary: spec.summary,
      category: spec.category,
      detail: spec.detail,
      ms: ms !== undefined ? ms : null,
      ran: ms !== undefined,
    };
  });
}

export function extractSkuFromDocId(docId: string): string {
  const parts = docId.split("!");
  return parts[parts.length - 1] || docId;
}

export function formatProductPrice(hit: SearchProductHitDto): string | null {
  if (typeof hit.price !== "number" || !Number.isFinite(hit.price)) {
    return null;
  }
  const currency = hit.currency || "USD";
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
    }).format(hit.price);
  } catch {
    return `$${hit.price.toFixed(2)}`;
  }
}

export function resolveCatalogPreviewImage(
  hit: SearchProductHitDto,
  index = 0,
): { readonly webp: string; readonly jpg: string } {
  if (
    hit.image &&
    !hit.image.startsWith("data:image/svg+xml") &&
    !hit.image.includes("placeholder")
  ) {
    return { webp: hit.image, jpg: hit.image };
  }
  const hay = `${hit.title ?? ""} ${hit.brand ?? ""}`.toLowerCase();
  let slug = "prod-home-appliance";
  if (/exhaust|bath|whisper|vent/.test(hay)) {
    slug = "prod-bath-vent";
  } else if (/fan|ventilador|air|blade/.test(hay)) {
    slug = "prod-ceiling-fan";
  } else if (/drill|dewalt|makita|saw|tool|impact|driver/.test(hay)) {
    slug = "prod-power-drill";
  } else if (/lamp|light|chandelier|pendant|bulb|sconce/.test(hay)) {
    slug = "prod-pendant-lamp";
  } else if (/headphone|speaker|audio|earbud|sound|mic/.test(hay)) {
    slug = "prod-smart-audio";
  } else {
    const rotation = [
      "prod-home-appliance",
      "prod-pendant-lamp",
      "prod-smart-audio",
      "prod-ceiling-fan",
    ] as const;
    slug = rotation[index % rotation.length];
  }
  return {
    webp: `/images/catalog/${slug}.webp`,
    jpg: `/images/catalog/${slug}.jpg`,
  };
}
