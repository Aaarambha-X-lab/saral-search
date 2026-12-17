"use client";

import React from "react";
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
  return (
    <div>
      <section className="relative pt-24 pb-14 md:pt-28 md:pb-20">
        <div
          className="pointer-events-none absolute top-0 left-1/2 -z-10 -translate-x-1/2"
          aria-hidden="true"
        >
          <img
            src="/images/stripes.svg"
            width={768}
            height={432}
            alt=""
            className="max-w-none opacity-80"
          />
        </div>
        <div
          className="pointer-events-none absolute -top-24 left-1/2 -z-10 ml-96 -translate-x-1/2"
          aria-hidden="true"
        >
          <div className="anvi-ambient-orb h-72 w-72 rounded-full" />
        </div>

        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="mx-auto max-w-4xl pb-9 text-center md:pb-11">
            <div className="anvi-hairline-y mb-4 flex flex-wrap items-center justify-center gap-3 py-2">
              <div className="flex -space-x-2.5">
                {["01", "02", "03", "04", "05", "06"].map((num) => (
                  <img
                    key={num}
                    src={`/images/avatar-${num}.jpg`}
                    width={28}
                    height={28}
                    alt=""
                    className="box-content h-7 w-7 rounded-full border-2 border-canvas object-cover"
                  />
                ))}
              </div>
              <span className="text-xs font-medium text-ink-secondary sm:text-sm">
                Built for Enterprise Retail CTOs, Search Architects &amp;
                Merchandising Teams
              </span>
            </div>

            <h1 className="anvi-hero-h1 anvi-hairline-y mb-4 py-3">
              Move off legacy Endeca. Run explainable commerce search inside
              your own VPC.
            </h1>

            <p className="anvi-lead mx-auto mb-6 max-w-2xl">
              Rented search clouds leak shopper intent and charge per query;
              legacy Endeca traps teams in brittle keyword rules. Anvi pairs
              Apache Solr 10 hybrid vector retrieval with a self-explaining
              merchandiser workbench — backed by PostgreSQL 17 as your single
              source of truth.
            </p>

            <div className="anvi-hairline-y flex flex-col items-center justify-center gap-3 py-3 sm:flex-row">
              <button
                type="button"
                onClick={onOpenConsole}
                className="anvi-btn-primary min-h-12 w-full cursor-pointer px-6 py-3 sm:w-auto"
              >
                <span>Explore Live Search Showroom</span>
                <span>→</span>
              </button>
              <button
                type="button"
                onClick={onOpenArchitecture}
                className="anvi-btn-secondary min-h-12 w-full cursor-pointer px-6 py-3 sm:w-auto"
              >
                <span>Inspect 11-Stage Architecture</span>
              </button>
              <a
                href="/workbench/"
                className="anvi-btn-secondary min-h-12 w-full px-5 py-3 sm:w-auto"
              >
                <span>Merchandiser Workbench ↗</span>
              </a>
            </div>
          </div>

          <div className="mx-auto max-w-5xl">
            <div className="anvi-crosshair-frame">
              <EditorialPhotoFigure
                slug="hero-commerce-studio"
                alt="Retail merchandising director and principal search engineer reviewing a live commerce storefront and fabric swatches at a sunlit walnut table"
                width={1280}
                height={720}
                priority={true}
                aspectClass="aspect-[16/9]"
                sizes="(max-width: 1024px) 100vw, 1024px"
                caption="Anvi Commerce Search Studio — Merchandising and platform teams validating hybrid BM25 + 384-d vector rankings, campaign pins, and seasonal facet rules against the live 4,998-product ESCI catalog."
              />
            </div>

            <div className="anvi-surface-card mt-10 grid grid-cols-2 gap-4 p-5 tabular-nums md:grid-cols-4">
              <div>
                <div className="font-display text-2xl font-bold text-ink">
                  +0.035 nDCG
                </div>
                <div className="mt-0.5 text-xs text-ink-muted">
                  Measured ESCI Gain (0.527 → 0.569)
                </div>
              </div>
              <div>
                <div className="font-display text-2xl font-bold text-ink">
                  100% In-VPC
                </div>
                <div className="mt-0.5 text-xs text-ink-muted">
                  Zero External API or Font Egress
                </div>
              </div>
              <div>
                <div className="font-display text-2xl font-bold text-ink">
                  11 Stages
                </div>
                <div className="mt-0.5 text-xs text-ink-muted">
                  Explainable Per-Query Waterfall
                </div>
              </div>
              <div>
                <div className="font-display text-2xl font-bold text-ink">
                  PG17 → Solr 10
                </div>
                <div className="mt-0.5 text-xs text-ink-muted">
                  Blue/Green Verify-Before-Swap
                </div>
              </div>
            </div>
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
