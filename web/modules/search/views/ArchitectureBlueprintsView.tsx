"use client";

import React, { useState } from "react";
import { ARCHITECTURE_BLUEPRINTS } from "@/modules/search/models/architecture.data";

export function ArchitectureBlueprintsView() {
  const [activeId, setActiveId] = useState<string>(
    ARCHITECTURE_BLUEPRINTS[0].id
  );
  const current =
    ARCHITECTURE_BLUEPRINTS.find((b) => b.id === activeId) ??
    ARCHITECTURE_BLUEPRINTS[0];

  return (
    <section className="anvi-surface-card space-y-5 p-6 sm:p-7">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="anvi-eyebrow">
            Visual Engineering Blueprints · Grounded Production Schematics
          </div>
          <h2 className="mt-0.5 text-2xl">
            System Topology, Pipeline, Migration &amp; Benchmark Schematics
          </h2>
        </div>
        <span className="anvi-badge-accent px-2.5 py-1 anvi-mono font-semibold">
          6 Schematics · 0 Bytes Egress
        </span>
      </div>

      <div
        role="tablist"
        aria-label="Architecture Blueprints"
        className="flex flex-wrap gap-2"
      >
        {ARCHITECTURE_BLUEPRINTS.map((bp) => {
          const selected = bp.id === current.id;
          return (
            <button
              key={bp.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setActiveId(bp.id)}
              className={`min-h-10 cursor-pointer rounded-xl border px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                selected
                  ? "bg-cta text-cta-fg border-line-strong"
                  : "border-line bg-canvas text-ink-secondary hover:bg-elevated hover:text-ink"
              }`}
            >
              {bp.tabLabel}
            </button>
          );
        })}
      </div>

      <figure className="space-y-3">
        <div className="anvi-photo-frame aspect-[16/9]">
          <picture key={current.slug}>
            <source
              type="image/webp"
              srcSet={`/images/diagrams/${current.slug}-800w.webp 800w, /images/diagrams/${current.slug}-1408w.webp 1408w`}
              sizes="(max-width: 1024px) 100vw, 1080px"
            />
            <img
              src={`/images/diagrams/${current.slug}.jpg`}
              alt={current.title}
              width={1408}
              height={768}
              loading="lazy"
              decoding="async"
              className="h-full w-full object-contain"
            />
          </picture>
        </div>
        <figcaption className="anvi-ogilvy-caption">
          <strong className="text-ink">{current.title}:</strong>{" "}
          {current.caption}
        </figcaption>
      </figure>
    </section>
  );
}
