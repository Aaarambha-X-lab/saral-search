"use client";

import React from "react";
import { PERSONA_STORIES } from "@/modules/search/models/overview.data";
import { EditorialPhotoFigure } from "@/modules/search/views/EditorialPhotoFigure";

export interface OverviewStoriesSectionViewProps {
  readonly onLaunchQuery: (query: string) => void;
  readonly onOpenArchitecture: () => void;
}

export function OverviewStoriesSectionView({
  onLaunchQuery,
  onOpenArchitecture,
}: OverviewStoriesSectionViewProps) {
  return (
    <section className="border-y border-line bg-surface py-16 md:py-22">
      <div className="mx-auto max-w-6xl space-y-18 px-4 sm:px-6 md:space-y-24">
        <div className="mx-auto max-w-3xl space-y-2.5 text-center">
          <div className="anvi-eyebrow">Built For Every Commerce Search Stack</div>
          <h2>
            Power new storefronts or replace rented search SaaS and legacy
            engines — on one unified architecture.
          </h2>
        </div>

        {PERSONA_STORIES.map((story, idx) => {
          const reversed = idx % 2 === 1;
          return (
            <div
              key={story.id}
              className={`flex flex-col items-center gap-10 lg:gap-16 ${
                reversed ? "lg:flex-row-reverse" : "lg:flex-row"
              }`}
            >
              <div className="w-full space-y-5 lg:basis-1/2">
                <div className="anvi-eyebrow">{story.eyebrow}</div>
                <h3>{story.title}</h3>
                <p className="text-base leading-relaxed">{story.narrative}</p>
                <ul className="space-y-3 pt-1">
                  {story.points.map((pt) => (
                    <li
                      key={pt}
                      className="flex items-start gap-3 text-sm text-ink-secondary sm:text-base"
                    >
                      <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-cta text-xs font-bold text-cta-fg">
                        ✓
                      </span>
                      <span>{pt}</span>
                    </li>
                  ))}
                </ul>
                <div className="flex flex-wrap items-center gap-3 pt-3">
                  <button
                    type="button"
                    onClick={() => onLaunchQuery(story.sampleQuery)}
                    className="anvi-btn-primary min-h-11 cursor-pointer px-5 py-2.5"
                  >
                    <span>{story.primaryCta}</span>
                    <span>↗</span>
                  </button>
                  <button
                    type="button"
                    onClick={onOpenArchitecture}
                    className="anvi-btn-secondary min-h-11 cursor-pointer px-4 py-2.5"
                  >
                    <span>View Stage Contract</span>
                  </button>
                </div>
              </div>

              <div className="w-full lg:basis-1/2">
                <EditorialPhotoFigure
                  slug={story.photoSlug}
                  alt={story.title}
                  width={1152}
                  height={864}
                  aspectClass="aspect-[4/3]"
                  sizes="(max-width: 1024px) 100vw, 540px"
                  caption={story.caption}
                />
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
