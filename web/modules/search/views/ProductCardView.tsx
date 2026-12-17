"use client";

import React, { useState } from "react";
import type { SearchProductHitDto } from "@/modules/search/models/search.model";
import {
  extractSkuFromDocId,
  formatProductPrice,
} from "@/modules/search/services/search.service";

export interface ProductCardViewProps {
  readonly hit: SearchProductHitDto;
  readonly onInspect: (doc: SearchProductHitDto) => void;
}

export function ProductCardView({ hit, onInspect }: ProductCardViewProps) {
  const [copied, setCopied] = useState<boolean>(false);
  const sku = extractSkuFromDocId(hit.doc_id);
  const priceLabel = formatProductPrice(hit);

  return (
    <article className="flex flex-col justify-between rounded-2xl border bg-[var(--anvi-surface)] p-4 transition hover:border-indigo-500/50">
      <div className="flex gap-3.5">
        {hit.image && (
          <img
            src={hit.image}
            alt={hit.title || sku}
            width={76}
            height={76}
            loading="lazy"
            className="h-19 w-19 shrink-0 rounded-xl border bg-[var(--anvi-sunk)] object-cover"
          />
        )}
        <div className="min-w-0 flex-1">
          <h3 className="line-clamp-2 text-sm font-semibold leading-snug text-[var(--anvi-ink)]">
            {hit.title || sku}
          </h3>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {hit.brand && (
              <span className="rounded border bg-[var(--anvi-sunk)] px-2 py-0.5 font-mono text-xs font-medium">
                {hit.brand}
              </span>
            )}
            <button
              type="button"
              onClick={() => {
                void navigator.clipboard?.writeText(sku);
                setCopied(true);
                setTimeout(() => setCopied(false), 1200);
              }}
              className="min-h-7 rounded border px-2 py-0.5 font-mono text-xs text-indigo-400 hover:border-indigo-500"
            >
              {copied ? "Copied!" : `SKU: ${sku}`}
            </button>
            {hit.color && (
              <span className="rounded border px-2 py-0.5 font-mono text-xs text-[var(--anvi-ink-3)]">
                {hit.color}
              </span>
            )}
          </div>
        </div>
      </div>

      <div className="mt-3 flex items-center justify-between border-t pt-3">
        <div className="font-mono text-sm font-bold text-[var(--anvi-ink)]">
          {priceLabel ?? "Catalog Item"}
        </div>
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs text-[var(--anvi-ink-3)]">
            RRF {hit.score.toFixed(4)}
          </span>
          <button
            type="button"
            onClick={() => onInspect(hit)}
            className="min-h-9 rounded-lg border bg-[var(--anvi-sunk)] px-2.5 font-mono text-xs hover:border-indigo-500"
          >
            JSON
          </button>
        </div>
      </div>
    </article>
  );
}
