"use client";

import React, { useCallback, useEffect, useId, useRef } from "react";
import {
  AnviTabId,
  type AnviTabIdType,
  type HealthProbeDto,
} from "@/modules/search/models/search.model";

export interface AnviAppShellProps {
  readonly activeTab: AnviTabIdType;
  readonly onSelectTab: (tab: AnviTabIdType) => void;
  readonly theme: "light" | "dark";
  readonly onToggleTheme: () => void;
  readonly health: HealthProbeDto | null;
  readonly onOpenHealthModal: () => void;
  readonly children: React.ReactNode;
}

const PRIMARY_NAV: ReadonlyArray<{
  readonly id: AnviTabIdType;
  readonly label: string;
}> = [
  { id: AnviTabId.OVERVIEW, label: "Overview" },
  { id: AnviTabId.CONSOLE, label: "Search Showroom" },
  { id: AnviTabId.ARCHITECTURE, label: "Architecture & API" },
];

export function AnviAppShell({
  activeTab,
  onSelectTab,
  theme,
  onToggleTheme,
  health,
  onOpenHealthModal,
  children,
}: AnviAppShellProps) {
  const drawerId = useId().replace(/:/g, "-");
  const drawerRef = useRef<HTMLDivElement | null>(null);
  const scrollerRef = useRef<HTMLDivElement | null>(null);
  const sheetRef = useRef<HTMLElement | null>(null);
  const mainRef = useRef<HTMLElement | null>(null);

  const openDrawer = useCallback(() => {
    const drawer = drawerRef.current;
    const scroller = scrollerRef.current;
    if (!drawer || !scroller) return;
    if (typeof drawer.showPopover === "function") {
      try {
        drawer.showPopover();
      } catch {
        // already open
      }
    }
    scroller.scrollTo({ left: 0, behavior: "auto" });
    if (mainRef.current) mainRef.current.inert = true;
  }, []);

  const closeDrawer = useCallback(() => {
    const drawer = drawerRef.current;
    if (drawer && typeof drawer.hidePopover === "function") {
      try {
        drawer.hidePopover();
      } catch {
        // already closed
      }
    }
    if (mainRef.current) mainRef.current.inert = false;
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeDrawer();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [closeDrawer]);

  const isHealthy = Boolean(health?.postgres && health?.solr);

  return (
    <>
      {/* Native Swipe-to-Dismiss Mobile Off-Canvas Drawer (`ModernUI` Knob 11) */}
      <div
        ref={drawerRef}
        id={drawerId}
        className="Drawer"
        popover="manual"
        onClick={(e) => {
          if (sheetRef.current && !sheetRef.current.contains(e.target as Node)) {
            closeDrawer();
          }
        }}
      >
        <div ref={scrollerRef} className="Drawer-scroller">
          <nav
            ref={sheetRef}
            className="Drawer-sheet"
            tabIndex={-1}
            aria-label="Anvi Search Navigation Drawer"
          >
            <div className="flex items-center justify-between border-b border-line px-5 py-4">
              <div className="flex items-center gap-2.5">
                <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-cta font-display text-sm font-bold text-cta-fg">
                  अ
                </span>
                <div>
                  <div className="font-display text-base font-bold text-ink">
                    Anvi Search
                  </div>
                  <div className="anvi-mono text-ink-muted">
                    In-VPC Commerce Retrieval
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={closeDrawer}
                aria-label="Close navigation menu"
                className="anvi-btn-secondary min-h-11 min-w-11 px-3"
              >
                ✕
              </button>
            </div>

            <div className="flex flex-col gap-1.5 p-4">
              {PRIMARY_NAV.map((item) => {
                const active = activeTab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    aria-current={active ? "page" : undefined}
                    onClick={() => {
                      onSelectTab(item.id);
                      closeDrawer();
                    }}
                    className={`flex min-h-12 items-center justify-between rounded-xl px-4 text-left text-sm font-semibold transition-colors ${
                      active
                        ? "bg-cta text-cta-fg"
                        : "text-ink-secondary hover:bg-elevated hover:text-ink"
                    }`}
                  >
                    <span>{item.label}</span>
                    <span>→</span>
                  </button>
                );
              })}

              <a
                href="/workbench/"
                className="flex min-h-12 items-center justify-between rounded-xl px-4 text-sm font-semibold text-ink-secondary hover:bg-elevated hover:text-ink"
              >
                <span>Merchandiser Workbench</span>
                <span>↗</span>
              </a>
              <a
                href="/docs"
                target="_blank"
                rel="noreferrer"
                className="flex min-h-12 items-center justify-between rounded-xl px-4 text-sm font-semibold text-ink-secondary hover:bg-elevated hover:text-ink"
              >
                <span>OpenAPI Specification</span>
                <span>↗</span>
              </a>
            </div>

            <div className="border-t border-line px-5 py-3 anvi-mono text-ink-muted">
              PostgreSQL 17 Truth · Solr 10 Projection
            </div>
          </nav>
        </div>
      </div>

      {/* Cruip Floating Rounded-2xl Frosted Pill Header (`PublicSiteShell.tsx`) */}
      <header className="fixed top-3 z-40 w-full md:top-4">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="anvi-pill-header relative flex h-14 items-center justify-between gap-3 px-4">
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={openDrawer}
                aria-label="Open menu"
                className="anvi-btn-secondary inline-flex h-10 w-10 p-0 lg:hidden"
              >
                ☰
              </button>

              <button
                type="button"
                onClick={() => onSelectTab(AnviTabId.OVERVIEW)}
                className="flex shrink-0 cursor-pointer items-center gap-2.5 text-left"
              >
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-cta font-display text-sm font-bold text-cta-fg">
                  अ
                </span>
                <span className="leading-tight whitespace-nowrap">
                  <span className="block font-display text-sm font-bold tracking-tight text-ink">
                    Anvi Search
                  </span>
                  <span className="hidden text-xs text-ink-muted xl:block">
                    In-VPC Commerce Studio
                  </span>
                </span>
              </button>
            </div>

            <nav
              aria-label="Primary Navigation"
              className="hidden items-center gap-1 lg:flex"
            >
              {PRIMARY_NAV.map((item) => {
                const active = activeTab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    aria-current={active ? "page" : undefined}
                    onClick={() => onSelectTab(item.id)}
                    className={`cursor-pointer whitespace-nowrap rounded-lg px-3.5 py-1.5 text-sm font-medium transition-colors ${
                      active
                        ? "bg-cta text-cta-fg"
                        : "text-ink-secondary hover:bg-elevated hover:text-ink"
                    }`}
                  >
                    {item.label}
                  </button>
                );
              })}
              <a
                href="/workbench/"
                className="whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium text-ink-secondary transition-colors hover:bg-elevated hover:text-ink"
              >
                Workbench ↗
              </a>
            </nav>

            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                onClick={onOpenHealthModal}
                aria-label="Inspect cluster health"
                className="anvi-btn-secondary min-h-9 px-2.5 py-1.5 anvi-mono"
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    isHealthy ? "bg-hit" : "bg-warn"
                  }`}
                />
                <span className="hidden sm:inline">
                  {isHealthy ? "Solr 10 Live" : "Cluster Probe"}
                </span>
              </button>

              <button
                type="button"
                onClick={onToggleTheme}
                aria-label="Toggle optical surface theme"
                className="anvi-btn-secondary min-h-9 cursor-pointer px-2.5 py-1.5 text-xs"
              >
                <span>{theme === "light" ? "☾ Night" : "☀ Paper"}</span>
              </button>

              <button
                type="button"
                onClick={() => onSelectTab(AnviTabId.CONSOLE)}
                className="anvi-btn-primary hidden min-h-9 cursor-pointer px-3.5 py-1.5 text-xs md:inline-flex"
              >
                <span>Live Showroom</span>
                <span>→</span>
              </button>
            </div>
          </div>
        </div>
      </header>

      <main ref={mainRef} className="flex-1 pb-20 md:pb-0">
        {children}
      </main>

      {/* Mobile Native-App Thumb-Zone Tab Bar */}
      <nav className="pwa-bottom-nav" aria-label="Mobile Bottom Tabs">
        <button
          type="button"
          aria-current={activeTab === AnviTabId.OVERVIEW ? "page" : undefined}
          onClick={() => onSelectTab(AnviTabId.OVERVIEW)}
          className="pwa-tab-item"
        >
          <span>Overview</span>
        </button>
        <button
          type="button"
          aria-current={activeTab === AnviTabId.CONSOLE ? "page" : undefined}
          onClick={() => onSelectTab(AnviTabId.CONSOLE)}
          className="pwa-tab-item"
        >
          <span>Showroom</span>
        </button>
        <button
          type="button"
          aria-current={activeTab === AnviTabId.ARCHITECTURE ? "page" : undefined}
          onClick={() => onSelectTab(AnviTabId.ARCHITECTURE)}
          className="pwa-tab-item"
        >
          <span>Architecture</span>
        </button>
        <a href="/workbench/" className="pwa-tab-item">
          <span>Workbench ↗</span>
        </a>
      </nav>
    </>
  );
}
