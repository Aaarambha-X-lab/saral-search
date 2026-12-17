"use client";

import React, { useState } from "react";
import { DEMO_SHOWCASE_QUERIES } from "@/modules/search/models/architecture.data";
import { HERO_TOP_FEATURES } from "@/modules/search/models/overview.data";
import { EditorialPhotoFigure } from "@/modules/search/views/EditorialPhotoFigure";
import { OverviewChaptersView } from "@/modules/search/views/OverviewChaptersView";
import { OverviewStoriesSectionView } from "@/modules/search/views/OverviewStoriesSectionView";

export interface OverviewHeroViewProps {
  readonly onLaunchQuery: (query: string) => void;
  readonly onOpenConsole: () => void;
  readonly onOpenArchitecture: () => void;
}

export function OverviewHeroView({
  onLaunchQuery,
  onOpenConsole,
  onOpenArchitecture,
}: OverviewHeroViewProps) {
  const [heroQuery, setHeroQuery] = useState<string>("ceiling fan");

  return (
    <div>
      {/* 1. COMPACT ABOVE-THE-FOLD FIRST VIEWPORT: Headline + Live Search + Top 4 Features + Visual Proof */}
      <section className="relative pt-18 pb-8 md:pt-20 md:pb-10">
        <div
          className="anvi-hero-drafting-backdrop pointer-events-none absolute top-0 left-1/2 -z-10 h-96 w-full max-w-5xl -translate-x-1/2"
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute -top-24 left-1/2 -z-10 ml-96 -translate-x-1/2"
          aria-hidden="true"
        >
          <div className="anvi-ambient-orb h-64 w-64 rounded-full" />
        </div>

        <div className="mx-auto max-w-6xl space-y-5 px-4 sm:px-6">
          {/* Split 2-Column Hero so Text + Live Search + Photography fit cleanly in the 1st Viewport */}
          <div className="grid items-center gap-6 lg:grid-cols-12">
            <div className="space-y-3.5 lg:col-span-7">
              <div className="anvi-eyebrow">
                Sovereign In-VPC Hybrid Commerce Search &amp; Merchandising
              </div>

              <h1 className="anvi-hero-h1">
                Hybrid commerce search that understands intent and explains
                every rank.
              </h1>

              <p className="anvi-lead max-w-xl">
                Fuse lexical precision, cross-lingual 384-d vectors, Smart QA
                snippets, and full merchandiser control — running 100% inside
                your VPC with zero per-query cloud fees.
              </p>

              {/* Inline Try-Right-Now Search Bar directly in First Viewport */}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (heroQuery.trim()) onLaunchQuery(heroQuery.trim());
                }}
                className="flex flex-col gap-2 sm:flex-row"
              >
                <input
                  type="search"
                  value={heroQuery}
                  onChange={(e) => setHeroQuery(e.target.value)}
                  placeholder="Try a live query (e.g. ceiling fan, ventilador de techo, B07DK4XR2J)..."
                  aria-label="Try live catalog search"
                  className="anvi-input min-h-11 flex-1 px-3.5 text-sm font-medium"
                />
                <button
                  type="submit"
                  className="anvi-btn-primary min-h-11 shrink-0 cursor-pointer px-5"
                >
                  <span>Search Live</span>
                  <span>→</span>
                </button>
              </form>

              <div className="flex flex-wrap items-center gap-1.5">
                <span className="anvi-mono text-ink-muted">Instant:</span>
                {DEMO_SHOWCASE_QUERIES.slice(0, 4).map((q) => (
                  <button
                    key={q.query}
                    type="button"
                    onClick={() => onLaunchQuery(q.query)}
                    className="cursor-pointer rounded-full border border-line-strong bg-surface px-2.5 py-0.5 text-xs font-medium text-ink-secondary transition-colors hover:bg-elevated hover:text-ink"
                  >
                    {q.query}
                  </button>
                ))}
              </div>
            </div>

            <div className="lg:col-span-5">
              <EditorialPhotoFigure
                slug="hero-commerce-studio"
                alt="Merchandising lead and search architect reviewing live commerce catalog rankings"
                width={1280}
                height={720}
                priority={true}
                aspectClass="aspect-[16/10]"
                sizes="(max-width: 1024px) 100vw, 480px"
                caption="Live In-VPC Commerce Studio — Hybrid BM25 + 384-d ONNX retrieval paired with Wagtail merchandising rules over 4,998 products."
              />
            </div>
          </div>

          {/* Top 4 Platform Features Visible Immediately Above the Fold! */}
          <div className="grid gap-3 pt-1 sm:grid-cols-2 lg:grid-cols-4">
            {HERO_TOP_FEATURES.map((feat) => (
              <button
                key={feat.title}
                type="button"
                onClick={() => onLaunchQuery(feat.sampleQuery)}
                className="anvi-surface-card group flex cursor-pointer flex-col justify-between gap-2.5 p-3.5 text-left transition-colors hover:border-line-strong"
              >
                <div className="space-y-1">
                  <div className="anvi-eyebrow">{feat.eyebrow}</div>
                  <div className="anvi-card-title">{feat.title}</div>
                  <p className="text-xs leading-snug text-ink-secondary">
                    {feat.summary}
                  </p>
                </div>
                <div className="flex items-center justify-between border-t border-line pt-2">
                  <span className="anvi-badge-hit px-2 py-0.5 anvi-mono font-semibold">
                    {feat.metric}
                  </span>
                  <span className="anvi-mono font-semibold text-accent group-hover:underline">
                    Try live →
                  </span>
                </div>
              </button>
            ))}
          </div>
        </div>
      </section>

      <OverviewStoriesSectionView
        onLaunchQuery={onLaunchQuery}
        onOpenArchitecture={onOpenArchitecture}
      />

      <OverviewChaptersView
        onLaunchQuery={onLaunchQuery}
        onOpenConsole={onOpenConsole}
      />
    </div>
  );
}
