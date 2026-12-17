"use client";

import React, { useState } from "react";
import type { SearchProductHitDto } from "@/modules/search/models/search.model";
import {
  extractSkuFromDocId,
  formatProductPrice,
  resolveCatalogPreviewImage,
} from "@/modules/search/services/search.service";

export interface ProductCardViewProps {
  readonly hit: SearchProductHitDto;
  readonly rankIndex: number;
  readonly xrayOpen: boolean;
  readonly onInspect: (doc: SearchProductHitDto) => void;
}

/**
 * Boutique commerce catalog card adapted from `ModernUI/clothing-haru-boutique/components/Card/Card.tsx`:
 * Clean studio product photograph frame with gentle hover zoom, brand + title + price hierarchy,
 * and optional Rank X-Ray telemetry strip when merchandiser inspection is enabled.
 */
export function ProductCardView({
  hit,
  rankIndex,
  xrayOpen,
  onInspect,
}: ProductCardViewProps) {
  const [copied, setCopied] = useState<boolean>(false);
  const sku = extractSkuFromDocId(hit.doc_id);
  const priceLabel = formatProductPrice(hit);
  const preview = resolveCatalogPreviewImage(hit, rankIndex);

  return (
    <article className="anvi-surface-card group flex flex-col justify-between overflow-hidden transition-colors hover:border-line-strong">
      <div>
        <div className="relative aspect-[4/3] w-full overflow-hidden border-b border-line bg-elevated">
          <picture>
            <source type="image/webp" srcSet={preview.webp} />
            <img
              src={preview.jpg}
              alt={hit.title || sku}
              width={480}
              height={360}
              loading="lazy"
              className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
            />
          </picture>
          <span className="anvi-surface-card absolute top-2.5 left-2.5 px-2 py-0.5 anvi-mono font-semibold text-ink">
            #{rankIndex + 1}
          </span>
          {hit.availability === "in_stock" && (
            <span className="anvi-badge-hit absolute top-2.5 right-2.5 px-2 py-0.5 anvi-mono font-semibold">
              In Stock
            </span>
          )}
        </div>

        <div className="space-y-2 p-4">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span className="anvi-eyebrow">
              {hit.brand || "Catalog Item"}
            </span>
            <button
              type="button"
              onClick={() => {
                void navigator.clipboard?.writeText(sku);
                setCopied(true);
                setTimeout(() => setCopied(false), 1200);
              }}
              className="cursor-pointer rounded border border-line bg-elevated px-2 py-0.5 anvi-mono text-ink-muted hover:border-line-strong hover:text-ink"
            >
              {copied ? "Copied" : sku}
            </button>
          </div>

          <h3 className="anvi-card-title line-clamp-2">
            {hit.title || sku}
          </h3>

          {hit.color && (
            <div className="text-xs text-ink-muted">Finish: {hit.color}</div>
          )}
        </div>
      </div>

      <div className="border-t border-line px-4 py-3">
        <div className="flex items-center justify-between gap-2">
          <div className="font-display text-base font-bold tabular-nums text-ink">
            {priceLabel ?? "View Details"}
          </div>
          <button
            type="button"
            onClick={() => onInspect(hit)}
            className="anvi-btn-secondary min-h-8 cursor-pointer px-3 py-1 text-xs"
          >
            {xrayOpen ? "Explain JSON" : "Quick View"}
          </button>
        </div>

        {xrayOpen && (
          <div className="mt-2.5 flex items-center justify-between border-t border-dashed border-line pt-2 anvi-mono text-ink-muted">
            <span>Fused RRF Score</span>
            <strong className="text-accent">{hit.score.toFixed(4)}</strong>
          </div>
        )}
      </div>
    </article>
  );
}
