"use client";

import React, { useCallback, useEffect, useId, useRef } from "react";
import { AnviTabId, type AnviTabIdType, type HealthProbeDto } from "@/modules/search/models/search.model";

export interface AnviAppShellProps {
  readonly activeTab: AnviTabIdType;
  readonly onSelectTab: (tab: AnviTabIdType) => void;
  readonly theme: "dark" | "light";
  readonly onToggleTheme: () => void;
  readonly health: HealthProbeDto | null;
  readonly onOpenHealthModal: () => void;
  readonly children: React.ReactNode;
}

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
            <div className="flex items-center justify-between border-b px-5 py-4">
              <div>
                <div className="font-nacelle text-lg font-semibold">
                  anvi<span className="text-indigo-500">search</span>
                </div>
                <div className="font-mono text-xs opacity-70">
                  100% In-VPC · Apache Solr 10
                </div>
              </div>
              <button
                type="button"
                onClick={closeDrawer}
                aria-label="Close navigation menu"
                className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg border"
              >
                ✕
              </button>
            </div>

            <div className="flex flex-col gap-1.5 p-4">
              <button
                type="button"
                onClick={() => {
                  onSelectTab(AnviTabId.OVERVIEW);
                  closeDrawer();
                }}
                className={`flex min-h-12 items-center justify-between rounded-xl px-4 text-left text-sm font-medium ${activeTab === AnviTabId.OVERVIEW ? "bg-indigo-500/15 text-indigo-400" : ""}`}
              >
                <span>Platform Overview</span>
                <span className="font-mono text-xs">01</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  onSelectTab(AnviTabId.CONSOLE);
                  closeDrawer();
                }}
                className={`flex min-h-12 items-center justify-between rounded-xl px-4 text-left text-sm font-medium ${activeTab === AnviTabId.CONSOLE ? "bg-indigo-500/15 text-indigo-400" : ""}`}
              >
                <span>Live Search Console</span>
                <span className="font-mono text-xs">02</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  onSelectTab(AnviTabId.ARCHITECTURE);
                  closeDrawer();
                }}
                className={`flex min-h-12 items-center justify-between rounded-xl px-4 text-left text-sm font-medium ${activeTab === AnviTabId.ARCHITECTURE ? "bg-indigo-500/15 text-indigo-400" : ""}`}
              >
                <span>11-Stage Architecture</span>
                <span className="font-mono text-xs">03</span>
              </button>
              <a
                href="/workbench/"
                className="flex min-h-12 items-center justify-between rounded-xl px-4 text-sm font-medium"
              >
                <span>Merchandiser Workbench</span>
                <span>↗</span>
              </a>
              <a
                href="/docs"
                target="_blank"
                rel="noreferrer"
                className="flex min-h-12 items-center justify-between rounded-xl px-4 text-sm font-medium"
              >
                <span>OpenAPI Specification</span>
                <span>↗</span>
              </a>
            </div>

            <div className="border-t px-5 py-3 font-mono text-xs opacity-70">
              Postgres SOT · Solr 10 Projection
            </div>
          </nav>
        </div>
      </div>

      <header className="sticky top-0 z-30 border-b bg-[var(--anvi-surface)]/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={openDrawer}
              aria-label="Open menu"
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg border md:hidden"
            >
              ☰
            </button>
            <button
              type="button"
              onClick={() => onSelectTab(AnviTabId.OVERVIEW)}
              className="flex min-h-11 items-center gap-2.5 text-left"
            >
              <span className="grid h-9 w-9 place-items-center rounded-lg bg-indigo-500 font-nacelle text-base font-bold text-gray-950 shadow-sm">
                अ
              </span>
              <div>
                <div className="font-nacelle text-lg font-semibold leading-tight">
                  anvi<span className="text-indigo-500">search</span>
                </div>
                <div className="font-mono text-xs opacity-70">
                  अन्वेषण · Solr 10 In-VPC
                </div>
              </div>
            </button>
            <span className="hidden rounded-full border border-indigo-500/35 bg-indigo-500/10 px-2.5 py-1 font-mono text-xs font-medium text-indigo-400 lg:inline-block">
              100% IN-VPC
            </span>
          </div>

          <nav className="hidden items-center gap-1.5 md:flex" aria-label="Primary navigation">
            <button
              type="button"
              onClick={() => onSelectTab(AnviTabId.OVERVIEW)}
              className={`min-h-10 rounded-lg px-3.5 text-sm font-medium transition ${activeTab === AnviTabId.OVERVIEW ? "border border-indigo-500/40 bg-indigo-500/15 text-indigo-400" : "opacity-80 hover:opacity-100"}`}
            >
              Platform Overview
            </button>
            <button
              type="button"
              onClick={() => onSelectTab(AnviTabId.CONSOLE)}
              className={`min-h-10 rounded-lg px-3.5 text-sm font-medium transition ${activeTab === AnviTabId.CONSOLE ? "border border-indigo-500/40 bg-indigo-500/15 text-indigo-400" : "opacity-80 hover:opacity-100"}`}
            >
              Interactive Console
            </button>
            <button
              type="button"
              onClick={() => onSelectTab(AnviTabId.ARCHITECTURE)}
              className={`min-h-10 rounded-lg px-3.5 text-sm font-medium transition ${activeTab === AnviTabId.ARCHITECTURE ? "border border-indigo-500/40 bg-indigo-500/15 text-indigo-400" : "opacity-80 hover:opacity-100"}`}
            >
              11-Stage Architecture
            </button>
            <a
              href="/workbench/"
              className="inline-flex min-h-10 items-center rounded-lg border px-3 text-sm font-medium transition hover:border-indigo-500/50"
            >
              Workbench ↗
            </a>
            <a
              href="/docs"
              target="_blank"
              rel="noreferrer"
              className="hidden min-h-10 items-center rounded-lg border px-3 font-mono text-xs font-medium xl:inline-flex"
            >
              API ↗
            </a>
          </nav>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onOpenHealthModal}
              aria-label="Inspect cluster health"
              className="inline-flex min-h-11 items-center gap-2 rounded-lg border px-3 font-mono text-xs font-medium"
            >
              <span
                className={`h-2.5 w-2.5 rounded-full ${isHealthy ? "bg-emerald-500" : "bg-amber-500"}`}
              />
              <span className="hidden sm:inline">
                {health?.collection || "Health"}
              </span>
            </button>
            <button
              type="button"
              onClick={onToggleTheme}
              aria-label="Toggle color theme"
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg border px-3 text-xs font-medium"
            >
              {theme === "dark" ? "☀️ Light" : "🌙 Dark"}
            </button>
          </div>
        </div>
      </header>

      <main ref={mainRef} className="flex-1 pb-20 md:pb-8">
        {children}
      </main>

      <nav className="pwa-bottom-nav" aria-label="Mobile Bottom Tabs">
        <button
          type="button"
          onClick={() => onSelectTab(AnviTabId.OVERVIEW)}
          className={`flex min-h-12 flex-col items-center justify-center gap-0.5 text-xs font-medium ${activeTab === AnviTabId.OVERVIEW ? "text-indigo-400" : "opacity-75"}`}
        >
          <span>🏠</span>
          <span>Overview</span>
        </button>
        <button
          type="button"
          onClick={() => onSelectTab(AnviTabId.CONSOLE)}
          className={`flex min-h-12 flex-col items-center justify-center gap-0.5 text-xs font-medium ${activeTab === AnviTabId.CONSOLE ? "text-indigo-400" : "opacity-75"}`}
        >
          <span>⚡</span>
          <span>Search</span>
        </button>
        <button
          type="button"
          onClick={() => onSelectTab(AnviTabId.ARCHITECTURE)}
          className={`flex min-h-12 flex-col items-center justify-center gap-0.5 text-xs font-medium ${activeTab === AnviTabId.ARCHITECTURE ? "text-indigo-400" : "opacity-75"}`}
        >
          <span>🏗️</span>
          <span>11 Stages</span>
        </button>
        <a
          href="/workbench/"
          className="flex min-h-12 flex-col items-center justify-center gap-0.5 text-xs font-medium opacity-75"
        >
          <span>🎛️</span>
          <span>Workbench</span>
        </a>
      </nav>
    </>
  );
}
