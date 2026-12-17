"use client";

import React from "react";
import {
  AnviTabId,
  type AnviTabIdType,
} from "@/modules/search/models/search.model";

export interface AnviFooterViewProps {
  readonly collectionName: string;
  readonly onSelectTab: (tab: AnviTabIdType) => void;
  readonly onOpenHealthModal: () => void;
}

export function AnviFooterView({
  collectionName,
  onSelectTab,
  onOpenHealthModal,
}: AnviFooterViewProps) {
  return (
    <footer className="border-t border-line bg-surface py-12">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <div className="grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-2.5">
            <div className="flex items-center gap-2">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-cta font-display text-xs font-bold text-cta-fg">
                अ
              </span>
              <span className="font-display text-base font-bold text-ink">
                Anvi Search
              </span>
            </div>
            <p className="text-xs leading-relaxed text-ink-muted">
              From Sanskrit अन्वेषण (anveshana): sovereign In-VPC hybrid
              commerce search, cross-lingual retrieval, and explainable
              merchandising — replacing rented search clouds and legacy engines.
            </p>
          </div>

          <div className="space-y-2">
            <div className="anvi-eyebrow">Platform</div>
            <ul className="space-y-1.5 text-sm text-ink-secondary">
              <li>
                <button
                  type="button"
                  onClick={() => onSelectTab(AnviTabId.OVERVIEW)}
                  className="cursor-pointer hover:text-ink"
                >
                  Platform Overview
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => onSelectTab(AnviTabId.CONSOLE)}
                  className="cursor-pointer hover:text-ink"
                >
                  Live Search Showroom
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => onSelectTab(AnviTabId.ARCHITECTURE)}
                  className="cursor-pointer hover:text-ink"
                >
                  11-Stage Architecture &amp; API
                </button>
              </li>
            </ul>
          </div>

          <div className="space-y-2">
            <div className="anvi-eyebrow">Operations</div>
            <ul className="space-y-1.5 text-sm text-ink-secondary">
              <li>
                <a href="/workbench/" className="hover:text-ink">
                  Merchandiser Workbench (/workbench/) ↗
                </a>
              </li>
              <li>
                <a
                  href="/docs"
                  target="_blank"
                  rel="noreferrer"
                  className="hover:text-ink"
                >
                  OpenAPI Specification (/docs) ↗
                </a>
              </li>
              <li>
                <button
                  type="button"
                  onClick={onOpenHealthModal}
                  className="cursor-pointer hover:text-ink"
                >
                  In-VPC Cluster Health Probe
                </button>
              </li>
            </ul>
          </div>

          <div className="space-y-2">
            <div className="anvi-eyebrow">Truth &amp; License</div>
            <p className="text-xs leading-relaxed text-ink-muted">
              PostgreSQL 17 is the single source of truth; Apache Solr 10 (
              {collectionName}) is a disposable blue/green projection. Free for
              non-production demo &amp; evaluation; Commercial License required
              from AarambhaX Lab for production use.
            </p>
          </div>
        </div>
      </div>
    </footer>
  );
}
