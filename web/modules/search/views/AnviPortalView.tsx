"use client";

import React, { useEffect, useState } from "react";
import { AnviAppShell } from "@/components/pwa/AnviAppShell";
import { useAnviSearch } from "@/modules/search/hooks/useAnviSearch";
import {
  AnviTabId,
  type AnviTabIdType,
} from "@/modules/search/models/search.model";
import { AnviFooterView } from "@/modules/search/views/AnviFooterView";
import { ArchitectureSpecView } from "@/modules/search/views/ArchitectureSpecView";
import { OverviewHeroView } from "@/modules/search/views/OverviewHeroView";
import { SearchConsoleView } from "@/modules/search/views/SearchConsoleView";

const THEME_STORAGE_KEY = "anvi-optical-theme";

export function AnviPortalView() {
  const search = useAnviSearch();
  const [activeTab, setActiveTab] = useState<AnviTabIdType>(AnviTabId.OVERVIEW);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [healthModalOpen, setHealthModalOpen] = useState<boolean>(false);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === "dark" || saved === "light") {
        setTheme(saved);
        document.documentElement.setAttribute("data-theme", saved);
      } else {
        document.documentElement.setAttribute("data-theme", "light");
      }
    } catch {
      document.documentElement.setAttribute("data-theme", "light");
    }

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
    const next = theme === "light" ? "dark" : "light";
    setTheme(next);
    document.documentElement.setAttribute("data-theme", next);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // storage blocked in private mode
    }
  };

  const openHealth = () => {
    void search.refreshHealth();
    setHealthModalOpen(true);
  };

  return (
    <AnviAppShell
      activeTab={activeTab}
      onSelectTab={selectTab}
      theme={theme}
      onToggleTheme={toggleTheme}
      health={search.health}
      onOpenHealthModal={openHealth}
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
        <SearchConsoleView
          search={search}
          isActive={activeTab === AnviTabId.CONSOLE}
        />
      </div>

      {activeTab === AnviTabId.ARCHITECTURE && (
        <ArchitectureSpecView
          onOpenConsole={() => selectTab(AnviTabId.CONSOLE)}
        />
      )}

      <AnviFooterView
        collectionName={search.health?.collection || "catalog_live"}
        onSelectTab={selectTab}
        onOpenHealthModal={openHealth}
      />

      {healthModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/80 p-4 backdrop-blur-sm"
          onClick={() => setHealthModalOpen(false)}
        >
          <div
            className="anvi-surface-card w-full max-w-md p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between border-b border-line pb-3">
              <span className="font-display text-base font-bold text-ink">
                In-VPC Cluster Health (/health)
              </span>
              <button
                type="button"
                onClick={() => setHealthModalOpen(false)}
                aria-label="Close health modal"
                className="anvi-btn-secondary min-h-9 min-w-9 px-2.5 anvi-mono"
              >
                ✕
              </button>
            </div>
            {search.healthError ? (
              <div className="anvi-badge-danger p-3 anvi-mono">
                {search.healthError}
              </div>
            ) : (
              <pre className="overflow-auto rounded-xl border border-line bg-elevated p-4 anvi-mono leading-relaxed text-ink">
                {JSON.stringify(search.health, null, 2)}
              </pre>
            )}
          </div>
        </div>
      )}
    </AnviAppShell>
  );
}
