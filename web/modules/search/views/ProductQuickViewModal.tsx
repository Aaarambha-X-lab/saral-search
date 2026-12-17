"use client";

import React from "react";
import type { SearchProductHitDto } from "@/modules/search/models/search.model";
import {
  extractSkuFromDocId,
  formatProductPrice,
  resolveCatalogPreviewImage,
} from "@/modules/search/services/search.service";

export interface ProductQuickViewModalProps {
  readonly doc: SearchProductHitDto;
  readonly onClose: () => void;
}

export function ProductQuickViewModal({
  doc,
  onClose,
}: ProductQuickViewModalProps) {
  return (
    <div
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/80 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="anvi-surface-card max-h-[84dvh] w-full max-w-2xl overflow-y-auto p-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between border-b border-line pb-3">
          <div>
            <div className="anvi-eyebrow">
              {doc.brand || "Catalog Document"}
            </div>
            <div className="font-display text-base font-bold text-ink">
              {doc.title || extractSkuFromDocId(doc.doc_id)}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close product modal"
            className="anvi-btn-secondary min-h-9 min-w-9 px-2.5 anvi-mono"
          >
            ✕
          </button>
        </div>

        <div className="mb-4 grid gap-4 sm:grid-cols-[180px_1fr]">
          <img
            src={resolveCatalogPreviewImage(doc, 0).jpg}
            alt={doc.title || doc.doc_id}
            width={180}
            height={180}
            className="aspect-square w-full rounded-xl border border-line object-cover"
          />
          <div className="space-y-2 text-sm">
            <div className="font-display text-xl font-bold text-ink">
              {formatProductPrice(doc) ?? "Catalog Item"}
            </div>
            <div className="anvi-mono text-ink-muted">
              Document ID: {doc.doc_id}
            </div>
            <div className="anvi-mono text-accent">
              Hybrid RRF Score: {doc.score.toFixed(4)}
            </div>
            {doc.category && (
              <p className="text-xs leading-relaxed">
                Category: {doc.category}
              </p>
            )}
          </div>
        </div>

        <div className="anvi-eyebrow mb-1.5">
          Raw Solr 10 Projection Payload
        </div>
        <pre className="max-h-60 overflow-auto rounded-xl border border-line bg-elevated p-4 anvi-mono leading-relaxed text-ink">
          {JSON.stringify(doc, null, 2)}
        </pre>
      </div>
    </div>
  );
}
