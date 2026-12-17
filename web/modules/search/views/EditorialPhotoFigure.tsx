"use client";

import React from "react";

export type EditorialPhotoSlug =
  | "hero-commerce-studio"
  | "story-endeca-migration"
  | "story-cross-lingual-retail"
  | "story-merchandiser-onboarding";

export interface EditorialPhotoFigureProps {
  readonly slug: EditorialPhotoSlug;
  readonly alt: string;
  readonly caption: string;
  readonly width: number;
  readonly height: number;
  readonly priority?: boolean;
  readonly aspectClass?: string;
  readonly sizes?: string;
}

/**
 * Ported directly from `aarambha-software/apps/factory-showroom/src/pages/EditorialPhotoFigure.tsx`:
 * Enforces ModernUI Knob 5 (WebP responsive srcset + zero CLS + LCP priority)
 * and Ogilvy's 4:1 Factual Caption Law directly beneath every photograph, using 100% global tokens.
 */
export function EditorialPhotoFigure({
  slug,
  alt,
  caption,
  width,
  height,
  priority = false,
  aspectClass = "aspect-[4/3]",
  sizes = "(max-width: 768px) 100vw, 560px",
}: EditorialPhotoFigureProps) {
  return (
    <figure className="group space-y-3">
      <div className={`anvi-photo-frame relative ${aspectClass}`}>
        <picture>
          <source
            type="image/webp"
            srcSet={`/images/photos/${slug}-640w.webp 640w, /images/photos/${slug}-1280w.webp 1280w`}
            sizes={sizes}
          />
          <img
            src={`/images/photos/${slug}.jpg`}
            alt={alt}
            width={width}
            height={height}
            loading={priority ? "eager" : "lazy"}
            fetchPriority={priority ? "high" : undefined}
            decoding={priority ? "sync" : "async"}
            className="h-full w-full object-cover transition-transform duration-700 group-hover:scale-[1.015]"
          />
        </picture>
      </div>
      <figcaption className="anvi-ogilvy-caption">{caption}</figcaption>
    </figure>
  );
}
