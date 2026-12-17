import type {
  HealthProbeDto,
  SearchResponseDto,
  SuggestItemDto,
} from "@/modules/search/models/search.model";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "";
const REQUEST_TIMEOUT_MS = 12_000;

export class SearchApiError extends Error {
  public readonly statusCode: number;

  public constructor(message: string, statusCode: number) {
    super(message);
    this.name = "SearchApiError";
    this.statusCode = statusCode;
  }
}

function buildHeaders(apiKey: string): Record<string, string> {
  const headers: Record<string, string> = {
    "content-type": "application/json",
  };
  const trimmed = apiKey.trim();
  if (trimmed.length > 0) {
    headers.authorization = `Bearer ${trimmed}`;
  }
  return headers;
}

async function fetchWithTimeout(
  path: string,
  init: RequestInit,
): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    return await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      signal: controller.signal,
    });
  } catch (err) {
    const msg =
      err instanceof Error && err.name === "AbortError"
        ? "Search request timed out after 12s"
        : "Unable to reach Anvi Search API";
    throw new SearchApiError(msg, 0);
  } finally {
    clearTimeout(timer);
  }
}

export async function postSearchQuery(
  payload: Readonly<Record<string, unknown>>,
  apiKey = "",
): Promise<SearchResponseDto> {
  const response = await fetchWithTimeout("/search", {
    method: "POST",
    headers: buildHeaders(apiKey),
    body: JSON.stringify(payload),
  });
  const body = (await response.json().catch(() => ({}))) as {
    detail?: unknown;
  } & Partial<SearchResponseDto>;

  if (!response.ok) {
    const detail =
      typeof body.detail === "string"
        ? body.detail
        : `Search failed with HTTP ${response.status}`;
    throw new SearchApiError(detail, response.status);
  }
  return body as SearchResponseDto;
}

export async function fetchSuggestions(
  query: string,
  siteId: string,
  apiKey = "",
): Promise<ReadonlyArray<SuggestItemDto>> {
  const trimmed = query.trim();
  if (trimmed.length < 2) {
    return [];
  }
  const params = new URLSearchParams({
    q: trimmed,
    site_id: siteId,
    limit: "7",
  });
  const response = await fetchWithTimeout(`/suggest?${params.toString()}`, {
    method: "GET",
    headers: buildHeaders(apiKey),
  });
  if (!response.ok) {
    return [];
  }
  const data = (await response.json()) as {
    suggestions?: ReadonlyArray<SuggestItemDto>;
  };
  return data.suggestions ?? [];
}

export async function fetchClusterHealth(): Promise<HealthProbeDto> {
  const response = await fetchWithTimeout("/health", {
    method: "GET",
    headers: { accept: "application/json" },
  });
  if (!response.ok) {
    throw new SearchApiError(
      `Health check returned HTTP ${response.status}`,
      response.status,
    );
  }
  return (await response.json()) as HealthProbeDto;
}
