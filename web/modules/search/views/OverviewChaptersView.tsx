"use client";

import React from "react";
import { DEMO_SHOWCASE_QUERIES } from "@/modules/search/models/architecture.data";
import {
  COMPARISON_ROWS,
  TIMELINE_STEPS,
} from "@/modules/search/models/overview.data";
import { EditorialPhotoFigure } from "@/modules/search/views/EditorialPhotoFigure";

export interface OverviewChaptersViewProps {
  readonly onLaunchQuery: (query: string) => void;
  readonly onOpenConsole: () => void;
}

export function OverviewChaptersView({
  onLaunchQuery,
  onOpenConsole,
}: OverviewChaptersViewProps) {
  return (
    <>
      <section className="anvi-contrast-band relative overflow-hidden py-20 md:py-24">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="mx-auto max-w-3xl space-y-4 pb-10 text-center">
            <div className="anvi-contrast-kicker anvi-mono uppercase tracking-widest">
              Live 4,998-Product ESCI Showroom · Try In One Click
            </div>
            <h2>
              Don’t take a benchmark on faith. Click any real shopper query and
              inspect the live ranking.
            </h2>
            <p className="text-base leading-relaxed">
              Every prompt below executes live against Apache Solr 10 and our
              in-process ONNX vector runtime — returning real catalog products,
              disjunctive facets, Smart Snippets, and an 11-stage timing trace.
            </p>
          </div>

          <div className="pb-10 text-center">
            <img
              src="/images/planet.png"
              width={200}
              height={200}
              loading="lazy"
              alt="Anvi Hybrid Retrieval Core"
              className="anvi-contrast-card mx-auto rounded-full border"
            />
          </div>

          <div className="anvi-contrast-card grid divide-y overflow-hidden rounded-2xl border sm:grid-cols-2 lg:grid-cols-3">
            {DEMO_SHOWCASE_QUERIES.map((item) => (
              <div
                key={item.query}
                className="anvi-contrast-card flex flex-col justify-between gap-4 border-b border-r p-6"
              >
                <div className="space-y-2">
                  <span className="anvi-contrast-kicker anvi-mono inline-block">
                    {item.badge}
                  </span>
                  <h3 className="text-lg font-bold">“{item.query}”</h3>
                  <p className="text-sm leading-relaxed">{item.desc}</p>
                </div>
                <div>
                  <button
                    type="button"
                    onClick={() => onLaunchQuery(item.query)}
                    className="anvi-btn-contrast-accent min-h-10 cursor-pointer px-4 py-2 text-xs"
                  >
                    <span>Run Live Query ↗</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="bg-canvas py-16 md:py-24">
        <div className="mx-auto max-w-6xl space-y-10 px-4 sm:px-6">
          <div className="mx-auto max-w-3xl space-y-3 text-center">
            <div className="anvi-eyebrow">Honest Architectural Comparison</div>
            <h2>
              Why engineering and retail leaders move from Oracle Endeca and
              rented search SaaS to Anvi.
            </h2>
          </div>

          <div className="anvi-surface-card overflow-x-auto">
            <table className="w-full min-w-[720px] border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-elevated">
                  <th className="py-4 px-5 font-display font-bold text-ink">
                    Architectural Reality
                  </th>
                  <th className="py-4 px-5 font-semibold text-ink-muted">
                    Legacy Oracle Endeca
                  </th>
                  <th className="py-4 px-5 font-semibold text-ink-muted">
                    Rented Cloud Search SaaS
                  </th>
                  <th className="bg-accent-soft py-4 px-5 font-display font-bold text-ink">
                    Anvi In-VPC Search
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {COMPARISON_ROWS.map((row) => (
                  <tr key={row.criterion}>
                    <th
                      scope="row"
                      className="bg-surface py-4 px-5 font-semibold text-ink"
                    >
                      {row.criterion}
                    </th>
                    <td className="py-4 px-5 text-ink-secondary">
                      {row.endeca}
                    </td>
                    <td className="py-4 px-5 text-ink-secondary">
                      {row.rentedSaas}
                    </td>
                    <td className="bg-accent-soft/60 py-4 px-5 font-semibold text-ink">
                      ✓ {row.anvi}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="border-t border-line bg-surface py-16 md:py-24">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="flex flex-col items-center gap-12 lg:flex-row lg:gap-16">
            <div className="w-full space-y-7 lg:basis-7/12">
              <div className="space-y-2">
                <div className="anvi-eyebrow">Measured Migration Path</div>
                <h2>
                  From legacy catalog feeds to verified hybrid production — in
                  four clear steps.
                </h2>
              </div>
              <ol className="space-y-5">
                {TIMELINE_STEPS.map((item, i) => (
                  <li key={item.phase} className="flex gap-4">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-cta anvi-mono font-bold text-cta-fg">
                      0{i + 1}
                    </span>
                    <div>
                      <span className="anvi-eyebrow">{item.phase}</span>
                      <h3 className="mt-0.5 text-lg font-bold">{item.title}</h3>
                      <p className="mt-1 text-sm leading-relaxed">
                        {item.detail}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>

            <div className="w-full lg:basis-5/12">
              <EditorialPhotoFigure
                slug="story-merchandiser-onboarding"
                alt="Search architect and retail brand leader reviewing live storefront rules"
                width={864}
                height={1152}
                aspectClass="aspect-[3/4]"
                sizes="(max-width: 1024px) 100vw, 440px"
                caption="Human-First Merchandiser Handoff — Merchandising teams author synonyms, pin SKUs, and preview date-triggered campaigns in /workbench/ without waiting on deploys."
              />
            </div>
          </div>
        </div>
      </section>

      <section className="bg-canvas py-16 md:py-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="anvi-contrast-band relative overflow-hidden rounded-3xl px-6 py-14 text-center md:px-14 md:py-20">
            <img
              src="/images/stripes-dark.svg"
              width={768}
              height={432}
              alt=""
              aria-hidden="true"
              className="pointer-events-none absolute top-0 left-1/2 max-w-none -translate-x-1/2 opacity-35"
            />
            <div className="relative z-10 mx-auto max-w-2xl space-y-6">
              <h2>
                Test Anvi on live hybrid, cross-lingual, and SKU queries right
                now.
              </h2>
              <p className="text-base leading-relaxed">
                Open the interactive commerce showroom to filter 4,998 products
                in real time, toggle 384-d vectors and MiniLM reranking, or step
                inside the Wagtail Merchandiser Workbench.
              </p>
              <div className="flex flex-col items-center justify-center gap-3 pt-2 sm:flex-row">
                <button
                  type="button"
                  onClick={onOpenConsole}
                  className="anvi-btn-contrast-accent min-h-12 w-full cursor-pointer px-6 py-3 sm:w-auto"
                >
                  <span>Open Live Search Showroom →</span>
                </button>
                <a
                  href="/workbench/"
                  className="anvi-contrast-card inline-flex min-h-12 w-full items-center justify-center rounded-xl border px-6 py-3 text-sm font-semibold sm:w-auto"
                >
                  <span>Open Merchandiser Workbench ↗</span>
                </a>
              </div>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
