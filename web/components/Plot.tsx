"use client";

import { useEffect, useRef, useState } from "react";

type PlotlyLike = {
  react: (el: HTMLElement, data: unknown[], layout: object, config: object) => Promise<unknown>;
  purge: (el: HTMLElement) => void;
  Plots?: { resize: (el: HTMLElement) => void };
};

const loadPlotly = async (): Promise<PlotlyLike> => {
  const mod = (await import("plotly.js-dist-min")) as unknown as { default?: PlotlyLike } & PlotlyLike;
  return mod.default ?? mod;
};

const BASE_LAYOUT = {
  margin: { l: 58, r: 18, t: 24, b: 48 },
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { family: "var(--font-geist-sans), Inter, system-ui, sans-serif", size: 12, color: "#475569" },
  xaxis: { gridcolor: "#f1f5f9", linecolor: "#e2e8f0", zerolinecolor: "#cbd5e1", tickfont: { size: 11, color: "#64748b" } },
  yaxis: { gridcolor: "#f1f5f9", linecolor: "#e2e8f0", zerolinecolor: "#cbd5e1", tickfont: { size: 11, color: "#64748b" } },
  legend: { orientation: "h", y: -0.22, font: { size: 11, color: "#334155" } },
  hoverlabel: {
    bgcolor: "#0f172a",
    bordercolor: "#0f172a",
    font: { family: "var(--font-geist-sans), Inter, system-ui, sans-serif", size: 12, color: "#f8fafc" },
  },
};

/** Thin client-only wrapper around plotly.js with responsive resize and loading skeleton. */
export default function Plot({
  data,
  layout = {},
  height = 320,
  label,
}: {
  data: unknown[];
  layout?: Record<string, unknown>;
  height?: number;
  label?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const el = ref.current;
    loadPlotly().then((Plotly) => {
      if (cancelled || !el) return;
      const merged = {
        ...BASE_LAYOUT,
        ...layout,
        xaxis: { ...BASE_LAYOUT.xaxis, ...((layout.xaxis as object) ?? {}) },
        yaxis: { ...BASE_LAYOUT.yaxis, ...((layout.yaxis as object) ?? {}) },
        legend: { ...BASE_LAYOUT.legend, ...((layout.legend as object) ?? {}) },
        height,
        autosize: true,
      };
      Plotly.react(el, data, merged, { displayModeBar: false, responsive: true }).then(() => {
        if (!cancelled) setReady(true);
      });
    });
    return () => {
      cancelled = true;
    };
  }, [data, layout, height]);

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => {
      loadPlotly().then((P) => {
        if (el.isConnected) P.Plots?.resize(el);
      });
    });
    ro.observe(el);
    return () => {
      ro.disconnect();
    };
  }, []);

  useEffect(() => {
    const el = ref.current;
    return () => {
      if (el) loadPlotly().then((P) => P.purge(el));
    };
  }, []);

  return (
    <div className="relative w-full" style={{ height }}>
      {!ready && (
        <div
          aria-hidden="true"
          className="absolute inset-0 animate-pulse rounded-xl bg-gradient-to-br from-slate-100 via-slate-50 to-slate-100"
        />
      )}
      <div
        ref={ref}
        style={{ height }}
        className="w-full"
        role={label ? "img" : undefined}
        aria-label={label}
      />
    </div>
  );
}
