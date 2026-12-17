"use client";

import React, { useEffect, useState } from "react";
import { AnviAppShell } from "@/components/pwa/AnviAppShell";
import { useAnviSearch } from "@/modules/search/hooks/useAnviSearch";
import {
  AnviTabId,
  type AnviTabIdType,
} from "@/modules/search/models/search.model";
import { ArchitectureSpecView } from "@/modules/search/views/ArchitectureSpecView";
import { OverviewHeroView } from "@/modules/search/views/OverviewHeroView";
import { SearchConsoleView } from "@/modules/search/views/SearchConsoleView";

export function AnviPortalView() {
  const search = useAnviSearch();
  const [activeTab, setActiveTab] = useState<AnviTabIdType>(AnviTabId.OVERVIEW);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [healthModalOpen, setHealthModalOpen] = useState<boolean>(false);

  useEffect(() => {
    const applyHash = () => {
      const h = window.location.hash;
      if (h === "#console" || h === "#search" || h === "#demo") {
        setActiveTab(AnviTabId.CONSOLE);
      } else if (h === "#arch" || h === "#architecture") {
        setActiveTab(AnviTabId.ARCHITECTURE);
      } else if (h === "#overview") {
        setActiveTab(AnviTabId.OVERVIEW);
      }
    };
    applyHash();
    window.addEventListener("hashchange", applyHash);
    return () => window.removeEventListener("hashchange", applyHash);
  }, []);

  const selectTab = (tab: AnviTabIdType) => {
    setActiveTab(tab);
    const nextHash =
      tab === AnviTabId.CONSOLE
        ? "#console"
        : tab === AnviTabId.ARCHITECTURE
          ? "#arch"
          : "#overview";
    window.history.replaceState(null, "", nextHash);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const toggleTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.setAttribute("data-theme", next);
  };

  return (
    <AnviAppShell
      activeTab={activeTab}
      onSelectTab={selectTab}
      theme={theme}
      onToggleTheme={toggleTheme}
      health={search.health}
      onOpenHealthModal={() => {
        void search.refreshHealth();
        setHealthModalOpen(true);
      }}
    >
      {activeTab === AnviTabId.OVERVIEW && (
        <OverviewHeroView
          onOpenConsole={() => selectTab(AnviTabId.CONSOLE)}
          onOpenArchitecture={() => selectTab(AnviTabId.ARCHITECTURE)}
          onLaunchQuery={(q) => {
            search.setQuery(q);
            search.setPage(0);
            selectTab(AnviTabId.CONSOLE);
            void search.executeSearch(q, 0);
          }}
        />
      )}

      <div className={activeTab === AnviTabId.CONSOLE ? "block" : "hidden"}>
        <SearchConsoleView search={search} isActive={activeTab === AnviTabId.CONSOLE} />
      </div>

      {activeTab === AnviTabId.ARCHITECTURE && <ArchitectureSpecView />}

      <footer className="border-t bg-[var(--anvi-surface)] px-4 py-4 font-mono text-xs text-[var(--anvi-ink-3)] sm:px-6">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2">
          <span>
            Anvi Search · In-VPC Apache Solr 10 + PostgreSQL 17 + ONNX Runtime
          </span>
          <span>
            Collection: {search.health?.collection || "catalog_live"} · 0%
            External Egress
          </span>
        </div>
      </footer>

      {healthModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
          onClick={() => setHealthModalOpen(false)}
        >
          <div
            className="w-full max-w-md rounded-2xl border bg-[var(--anvi-surface)] p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between border-b pb-3">
              <span className="font-nacelle text-lg font-semibold">
                In-VPC Cluster Health (/health)
              </span>
              <button
                type="button"
                onClick={() => setHealthModalOpen(false)}
                className="min-h-10 min-w-10 rounded-lg border font-mono text-xs"
              >
                ✕
              </button>
            </div>
            {search.healthError ? (
              <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3 font-mono text-xs text-red-400">
                {search.healthError}
              </div>
            ) : (
              <pre className="overflow-auto rounded-xl border bg-[var(--anvi-sunk)] p-4 font-mono text-xs leading-relaxed">
                {JSON.stringify(search.health, null, 2)}
              </pre>
            )}
          </div>
        </div>
      )}
    </AnviAppShell>
  );
}
