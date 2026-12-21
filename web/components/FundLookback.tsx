"use client";

import { useState } from "react";
import { fundLookback, searchFunds } from "@/lib/api";
import { inr, pct } from "@/lib/format";
import type { FundHit, FundLookback as Lookback } from "@/lib/types";
import { SearchIcon } from "./Icons";
import Plot from "./Plot";
import { Button, Card, Chip, Notice, Stat, Table, Td, Th } from "./ui";

const QUICK_QUERIES = [
  "nifty 50 index direct growth",
  "liquid fund direct growth",
  "gold etf",
  "flexi cap direct growth",
  "short term debt direct",
];

/** "What would my money be worth today if I had put it in this real fund?" Uses the numbers entered above. */
export default function FundLookback({ lump, monthly, years }: { lump: number; monthly: number; years: number }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<FundHit[] | null>(null);
  const [picked, setPicked] = useState<FundHit | null>(null);
  const [res, setRes] = useState<Lookback | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [kept, setKept] = useState<Lookback[]>([]);

  async function find(queryOverride?: string) {
    const query = (queryOverride ?? q).trim();
    setError(null);
    setHits(null);
    setRes(null);
    setPicked(null);
    if (query.length < 3) {
      setError("Type at least 3 letters of a fund name, for example: nifty 50 index direct.");
      return;
    }
    setBusy(true);
    try {
      setHits((await searchFunds(query)).results);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Search failed.");
    } finally {
      setBusy(false);
    }
  }

  async function look(h: FundHit) {
    setPicked(h);
    setRes(null);
    setError(null);
    const l = Number.isFinite(lump) ? lump : 0;
    const m = Number.isFinite(monthly) ? monthly : 0;
    if (!(l + m > 0) || !(years >= 1)) {
      setError("Fill in the amounts and years above first.");
      return;
    }
    setBusy(true);
    try {
      setRes(await fundLookback({ code: h.code, lump: l, monthly: m, years: Math.round(years) }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Lookback failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Real Indian Mutual Fund Lookback (AMFI / MFapi)"
      subtitle="See what the amounts above would be worth today in any real Indian mutual fund using actual NAV history. Compare up to 4 funds side by side."
      icon={<SearchIcon className="size-4" />}
    >
      <div className="mb-3 flex flex-wrap items-center gap-1.5">
        <span className="text-xs font-medium text-slate-500">Quick search:</span>
        {QUICK_QUERIES.map((qq) => (
          <button
            key={qq}
            type="button"
            onClick={() => {
              setQ(qq);
              void find(qq);
            }}
            className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
          >
            {qq}
          </button>
        ))}
      </div>

      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void find();
        }}
      >
        <label className="grow text-sm font-medium text-slate-800">
          Fund name
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="e.g. hdfc nifty 50 index direct growth"
            className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-normal text-slate-900 shadow-xs focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/15"
          />
        </label>
        <Button variant="secondary" type="submit" disabled={busy}>
          <SearchIcon className="size-4" />
          {busy && !picked ? "Searching…" : "Search funds"}
        </Button>
      </form>
      <p className="mt-1.5 text-xs text-slate-500">Only your search words are sent to MFapi; nothing personal leaves your browser.</p>

      {error && (
        <div className="mt-3">
          <Notice kind="error">{error}</Notice>
        </div>
      )}

      {hits && hits.length === 0 && <p className="mt-3 text-sm text-slate-700">No funds matched. Try fewer or different words.</p>}
      {hits && hits.length > 0 && (
        <ul className="mt-3 max-h-64 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200 text-sm">
          {hits.map((h) => (
            <li key={h.code}>
              <button
                type="button"
                onClick={() => void look(h)}
                aria-pressed={picked?.code === h.code}
                className={`flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left transition-colors hover:bg-slate-50 ${
                  picked?.code === h.code ? "bg-blue-50 font-semibold text-blue-900" : "text-slate-800"
                }`}
              >
                <span>{h.name}</span>
                <span className="shrink-0 text-xs text-slate-400">#{h.code}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {busy && picked && (
        <p className="mt-3 rounded-lg bg-blue-50 px-3 py-2 text-sm text-blue-900" role="status">
          Loading NAV history for {picked.name}…
        </p>
      )}

      {res && (
        <div className="mt-5 space-y-4 border-t border-slate-100 pt-5 animate-fade-up">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-base font-bold text-slate-900">{res.fund.name}</h3>
              <p className="text-xs text-slate-500">
                {[res.fund.house, res.fund.category].filter(Boolean).join(" · ")} · {res.period.start} to {res.period.end} ({res.period.years.toFixed(1)} years)
              </p>
            </div>
            <Button
              variant="secondary"
              className="!px-3 !py-1.5 !text-xs"
              disabled={kept.some((k) => k.fund.code === res.fund.code) || kept.length >= 4}
              onClick={() => setKept((k) => [...k, res])}
            >
              {kept.some((k) => k.fund.code === res.fund.code)
                ? "✓ Added to comparison"
                : kept.length >= 4
                  ? "Comparison full (4)"
                  : "+ Compare side by side"}
            </Button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Put in" value={inr(res.invested)} />
            <Stat
              label="Worth today"
              value={inr(res.value_now)}
              hint={res.gain >= 0 ? `+${inr(res.gain)} gain` : `-${inr(-res.gain)} loss`}
              tone={res.gain >= 0 ? "green" : "amber"}
            />
            <Stat label="Yearly return (XIRR)" value={res.annual_return == null ? "–" : pct(res.annual_return, 1)} hint="before tax & exit load" tone="blue" />
            <Stat label="Worst drawdown" value={pct(res.worst_fall, 0)} hint="peak to trough" tone="amber" />
          </div>
          <Plot
            height={300}
            label="Value of your money in the fund over time"
            data={[
              { x: res.series.date, y: res.series.invested, mode: "lines", name: "Money put in", line: { color: "#64748b", dash: "dash", width: 2 } },
              {
                x: res.series.date,
                y: res.series.value,
                mode: "lines",
                name: "Fund value",
                fill: "tonexty",
                fillcolor: "rgba(37,99,235,0.12)",
                line: { color: "#2563eb", width: 3 },
              },
            ]}
            layout={{
              margin: { l: 64, r: 16, t: 16, b: 68 },
              legend: { orientation: "h", y: -0.25 },
              yaxis: { tickformat: "~s", title: { text: "₹" } },
            }}
          />
          <p className="text-sm text-slate-700">
            {res.worst_12_months !== null && (
              <>
                Worst 12-month stretch: <strong>{pct(-res.worst_12_months, 0)}</strong>.{" "}
              </>
            )}
            Historical lookback only; never a recommendation.
          </p>
          <ul className="list-disc space-y-0.5 pl-5 text-xs text-slate-500">
            {res.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </div>
      )}

      {kept.length > 0 && (
        <div className="mt-6 border-t border-slate-200 pt-5">
          <div className="mb-3 flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-bold text-slate-900">Side-by-side fund comparison</h3>
              <Chip tone="blue">{kept.length} / 4</Chip>
            </div>
            <Button variant="ghost" className="!px-3 !py-1 !text-xs" onClick={() => setKept([])}>
              Clear all
            </Button>
          </div>
          <Table caption="Funds compared on the same amounts">
            <thead>
              <tr>
                <Th>Fund</Th>
                <Th align="right">Period</Th>
                <Th align="right">Put in</Th>
                <Th align="right">Worth today</Th>
                <Th align="right">XIRR</Th>
                <Th align="right">Worst fall</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {kept.map((k) => (
                <tr key={k.fund.code} className="hover:bg-slate-50/70">
                  <Td strong>{k.fund.name}</Td>
                  <Td align="right">{k.period.years.toFixed(1)} yrs</Td>
                  <Td align="right">{inr(k.invested)}</Td>
                  <Td align="right" strong>
                    {inr(k.value_now)}
                  </Td>
                  <Td align="right">{k.annual_return == null ? "–" : pct(k.annual_return, 1)}</Td>
                  <Td align="right">{pct(k.worst_fall, 0)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          {kept.length > 1 && (
            <div className="mt-4">
              <Plot
                height={300}
                label="Value of the same amounts in each fund over time"
                data={kept.map((k) => ({
                  x: k.series.date,
                  y: k.series.value,
                  mode: "lines",
                  name: (k.fund.name ?? String(k.fund.code)).slice(0, 36),
                  line: { width: 2.5 },
                }))}
                layout={{
                  margin: { l: 64, r: 16, t: 16, b: 86 },
                  legend: { orientation: "h", y: -0.3 },
                  yaxis: { tickformat: "~s", title: { text: "₹" } },
                }}
              />
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
