"use client";

import React, { useState } from "react";

export function ArchitectureLiveProbeView() {
  const [probeOutput, setProbeOutput] = useState<string>(
    '// Click "Run Live In-VPC Probe" to verify /health/live, /health/ready, and /v1/search in real time.',
  );
  const [isProbing, setIsProbing] = useState<boolean>(false);

  const runLiveProbe = async () => {
    setIsProbing(true);
    try {
      const [liveRes, readyRes, searchRes] = await Promise.all([
        fetch("/health/live"),
        fetch("/health/ready"),
        fetch("/v1/search", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            q: "ceiling fan",
            site_id: "US",
            rows: 2,
            semantic: true,
          }),
        }),
      ]);
      const searchJson = await searchRes.json();
      const report = {
        health_live: { status_code: liveRes.status, body: await liveRes.json() },
        health_ready: {
          status_code: readyRes.status,
          body: await readyRes.json(),
        },
        hybrid_search_canary: {
          status_code: searchRes.status,
          total_hits: searchJson.total,
          query_id: searchJson.query_id,
          stages_executed: (searchJson.diag?.stages ?? []).length,
        },
      };
      setProbeOutput(JSON.stringify(report, null, 2));
    } catch (err) {
      setProbeOutput(
        JSON.stringify(
          { error: err instanceof Error ? err.message : "Live probe failed" },
          null,
          2,
        ),
      );
    } finally {
      setIsProbing(false);
    }
  };

  return (
    <section className="anvi-surface-card space-y-4 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="anvi-eyebrow">
            GET /health/live · GET /health/ready · POST /v1/search
          </div>
          <h2 className="mt-0.5 text-xl">
            Live FastAPI &amp; Solr 10 Hybrid Retrieval Canary Probe
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isProbing}
            onClick={runLiveProbe}
            className="anvi-btn-primary min-h-10 cursor-pointer px-4 py-2 text-xs disabled:opacity-60"
          >
            <span>
              {isProbing ? "Probing Live Cluster..." : "▶ Run Live In-VPC Probe"}
            </span>
          </button>
          <a
            href="/docs"
            target="_blank"
            rel="noreferrer"
            className="anvi-btn-secondary min-h-10 px-3.5 py-2 text-xs"
          >
            <span>OpenAPI Swagger (/docs) ↗</span>
          </a>
        </div>
      </div>

      <pre className="max-h-80 overflow-x-auto rounded-xl border border-line bg-canvas p-4 anvi-mono leading-relaxed text-ink">
        {probeOutput}
      </pre>
    </section>
  );
}
