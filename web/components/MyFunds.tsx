"use client";

import { useState } from "react";
import { searchFunds, valueHoldings } from "@/lib/api";
import { inr } from "@/lib/format";
import type { Asset, FundHit, Holdings } from "@/lib/types";
import { SearchIcon } from "./Icons";
import { Button, Chip, Notice } from "./ui";

type Row = { code: number; name: string; units: string; cls: Asset | ""; nav?: number; navDate?: string; stale?: boolean; payout?: boolean };

type Other = { id: number; label: string; amount: string; cls: Asset | "" };

/** Things that have no live price here, so the amount is typed from a statement. NPS and "other" depend on how the money is invested, so the user chooses. */
const OTHER_KINDS: { label: string; cls: Asset | "" }[] = [
  { label: "Fixed deposit / recurring deposit", cls: "debt" },
  { label: "EPF / VPF", cls: "debt" },
  { label: "PPF", cls: "debt" },
  { label: "Direct stocks", cls: "equity" },
  { label: "Gold you would sell (coins, SGB)", cls: "gold" },
  { label: "NPS (depends on your choice)", cls: "" },
  { label: "Something else", cls: "" },
];

const CLASS_LABEL: Record<Asset, string> = { equity: "Equity", debt: "Debt", gold: "Gold" };
const QUICK = ["nifty 50 index direct growth", "flexi cap direct growth", "liquid fund direct growth", "gold etf"];

const num = (s: string) => {
  const n = Number(s.replace(/,/g, "").trim());
  return Number.isFinite(n) ? n : 0;
};

/**
 * "Fill this from my mutual funds": the user finds each fund, types the units held, and the amounts are valued at the latest
 * published prices (AMFI data via MFapi). Only the fund codes leave the server for the price service; the units are
 * multiplied here and on our own server, and nothing is saved. The equity/debt/gold label is a guess the user can change.
 */
export default function MyFunds({ onApply }: { onApply: (totals: Holdings, mode: "replace" | "add") => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<FundHit[] | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [busy, setBusy] = useState<"search" | "value" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [asOf, setAsOf] = useState<string | null>(null);
  const [others, setOthers] = useState<Other[]>([]);
  const [kind, setKind] = useState(OTHER_KINDS[0].label);

  async function find(query?: string) {
    const text = (query ?? q).trim();
    setError(null);
    setHits(null);
    if (text.length < 3) {
      setError("Type at least 3 letters of a fund name, for example: nifty 50 index direct.");
      return;
    }
    setBusy("search");
    try {
      setHits((await searchFunds(text)).results);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Search failed.");
    } finally {
      setBusy(null);
    }
  }

  function add(h: FundHit) {
    setRows((r) => (r.some((x) => x.code === h.code) || r.length >= 25 ? r : [...r, { code: h.code, name: h.name, units: "", cls: "" }]));
  }

  async function value() {
    setError(null);
    const items = rows.filter((r) => num(r.units) > 0).map((r) => ({ code: r.code, units: num(r.units) }));
    if (items.length === 0) {
      setError("Enter the number of units you hold for at least one fund.");
      return;
    }
    setBusy("value");
    try {
      const out = await valueHoldings(items);
      const by = new Map(out.holdings.map((h) => [h.code, h]));
      setRows((r) =>
        r.map((row) => {
          const h = by.get(row.code);
          return h
            ? { ...row, nav: h.nav, navDate: h.nav_date, stale: h.stale, payout: h.payout_plan, name: h.name ?? row.name, cls: row.cls || h.asset_class || "" }
            : row;
        }),
      );
      setAsOf(out.nav_dates.newest);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not value the funds.");
    } finally {
      setBusy(null);
    }
  }

  const valued = rows.filter((r) => r.nav !== undefined && num(r.units) > 0);
  const worth = (r: Row) => (r.nav ?? 0) * num(r.units);
  const totals: Holdings = { equity: 0, debt: 0, gold: 0 };
  let unplaced = 0;
  for (const r of valued) {
    if (r.stale) continue;
    if (r.cls) totals[r.cls] += worth(r);
    else unplaced += worth(r);
  }
  const otherRows = others.filter((o) => num(o.amount) > 0);
  for (const o of otherRows) {
    if (o.cls) totals[o.cls] += num(o.amount);
    else unplaced += num(o.amount);
  }
  const old = valued.filter((r) => r.stale);
  const payout = valued.filter((r) => r.payout && !r.stale);
  const ready = (valued.length > 0 || otherRows.length > 0) && unplaced === 0 && old.length === 0;
  const rounded: Holdings = { equity: Math.round(totals.equity), debt: Math.round(totals.debt), gold: Math.round(totals.gold) };

  return (
    <details className="group rounded-xl border border-slate-200/80 bg-slate-50/60 p-3.5">
      <summary className="cursor-pointer text-sm font-semibold text-slate-800">
        Fill this from my funds and other investments <span className="font-normal text-slate-500">(funds at today&apos;s AMFI prices; the rest typed in)</span>
      </summary>
      <div className="mt-3 space-y-3">
        <p className="text-xs text-slate-600">
          Find each fund and enter the units you hold (from your statement). We look up the latest published price. Only the fund codes are sent to the price
          service; your units are not, and nothing is saved.
        </p>

        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-medium text-slate-500">Quick search:</span>
          {QUICK.map((qq) => (
            <button
              key={qq}
              type="button"
              onClick={() => {
                setQ(qq);
                void find(qq);
              }}
              className="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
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
              placeholder="e.g. parag parikh flexi cap direct growth"
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-normal text-slate-900 shadow-xs focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/15"
            />
          </label>
          <Button variant="secondary" type="submit" disabled={busy !== null}>
            <SearchIcon className="size-4" />
            {busy === "search" ? "Searching…" : "Search funds"}
          </Button>
        </form>

        {hits && (
          <ul className="max-h-56 divide-y divide-slate-100 overflow-auto rounded-lg border border-slate-200 bg-white text-sm" aria-label="Search results">
            {hits.length === 0 && <li className="px-3 py-2 text-slate-500">No funds found. Try fewer words.</li>}
            {hits.map((h) => (
              <li key={h.code} className="flex items-center justify-between gap-3 px-3 py-1.5">
                <span className="text-slate-800">{h.name}</span>
                <button
                  type="button"
                  onClick={() => add(h)}
                  disabled={rows.some((r) => r.code === h.code)}
                  className="shrink-0 rounded-md border border-slate-300 px-2 py-0.5 text-xs font-semibold text-blue-700 hover:bg-blue-50 disabled:cursor-default disabled:text-slate-400 disabled:hover:bg-transparent"
                >
                  {rows.some((r) => r.code === h.code) ? "Added" : "Add"}
                </button>
              </li>
            ))}
          </ul>
        )}

        {error && <Notice kind="error">{error}</Notice>}

        {rows.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="w-full min-w-[34rem] text-left text-sm">
              <thead className="bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-semibold">Fund</th>
                  <th className="px-3 py-2 font-semibold">Units held</th>
                  <th className="px-3 py-2 text-right font-semibold">Price</th>
                  <th className="px-3 py-2 text-right font-semibold">Worth</th>
                  <th className="px-3 py-2 font-semibold">Counts as</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((r) => (
                  <tr key={r.code}>
                    <td className="max-w-xs px-3 py-1.5 text-slate-800">
                      {r.name}
                      {r.stale && <span className="mt-0.5 block text-xs font-medium text-red-700">Last price is from {r.navDate}. This fund may be closed or merged. Remove it, or use the amount from your statement instead.</span>}
                    </td>
                    <td className="px-3 py-1.5">
                      <input
                        aria-label={`Units held in ${r.name}`}
                        inputMode="decimal"
                        value={r.units}
                        onChange={(e) => setRows((all) => all.map((x) => (x.code === r.code ? { ...x, units: e.target.value } : x)))}
                        className="w-28 rounded-md border border-slate-300 px-2 py-1 tabular-nums focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/15"
                      />
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums text-slate-600">{r.nav !== undefined ? `₹${r.nav.toFixed(2)}` : "–"}</td>
                    <td className="px-3 py-1.5 text-right font-medium tabular-nums text-slate-900">{r.nav !== undefined && num(r.units) > 0 ? inr(worth(r)) : "–"}</td>
                    <td className="px-3 py-1.5">
                      <select
                        aria-label={`Count ${r.name} as`}
                        value={r.cls}
                        onChange={(e) => setRows((all) => all.map((x) => (x.code === r.code ? { ...x, cls: e.target.value as Asset | "" } : x)))}
                        className={`rounded-md border px-2 py-1 text-sm ${r.nav !== undefined && !r.cls ? "border-amber-400 bg-amber-50" : "border-slate-300 bg-white"}`}
                      >
                        <option value="">Choose…</option>
                        {(Object.keys(CLASS_LABEL) as Asset[]).map((a) => (
                          <option key={a} value={a}>
                            {CLASS_LABEL[a]}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="px-3 py-1.5 text-right">
                      <button type="button" onClick={() => setRows((all) => all.filter((x) => x.code !== r.code))} className="text-xs font-semibold text-slate-500 hover:text-red-700" aria-label={`Remove ${r.name}`}>
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {rows.length > 0 && (
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="secondary" onClick={() => void value()} disabled={busy !== null}>
              {busy === "value" ? "Getting prices…" : valued.length ? "Refresh prices" : "Value at today's prices"}
            </Button>
            {asOf && <Chip tone="blue">Latest published price: {asOf}</Chip>}
          </div>
        )}

        <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-sm font-semibold text-slate-800">Other investments (typed in, no live price)</p>
          <p className="text-xs text-slate-600">For things a price service cannot value: fixed deposits, EPF, PPF, direct stocks, gold you would sell. Type today&apos;s amount from your statement or app.</p>
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-xs font-medium text-slate-700">
              Type
              <select value={kind} onChange={(e) => setKind(e.target.value)} className="mt-1 block rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm">
                {OTHER_KINDS.map((k) => (
                  <option key={k.label} value={k.label}>
                    {k.label}
                  </option>
                ))}
              </select>
            </label>
            <Button
              variant="secondary"
              onClick={() => setOthers((o) => (o.length >= 25 ? o : [...o, { id: Date.now() + o.length, label: kind, amount: "", cls: OTHER_KINDS.find((k) => k.label === kind)?.cls ?? "" }]))}
            >
              Add
            </Button>
          </div>
          {others.length > 0 && (
            <ul className="divide-y divide-slate-100 text-sm">
              {others.map((o) => (
                <li key={o.id} className="flex flex-wrap items-center gap-2 py-1.5">
                  <span className="min-w-40 grow text-slate-800">{o.label}</span>
                  <input
                    aria-label={`Amount in ${o.label}`}
                    inputMode="decimal"
                    placeholder="Amount in ₹"
                    value={o.amount}
                    onChange={(e) => setOthers((all) => all.map((x) => (x.id === o.id ? { ...x, amount: e.target.value } : x)))}
                    className="w-36 rounded-md border border-slate-300 px-2 py-1 tabular-nums focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/15"
                  />
                  <select
                    aria-label={`Count ${o.label} as`}
                    value={o.cls}
                    onChange={(e) => setOthers((all) => all.map((x) => (x.id === o.id ? { ...x, cls: e.target.value as Asset | "" } : x)))}
                    className={`rounded-md border px-2 py-1 text-sm ${num(o.amount) > 0 && !o.cls ? "border-amber-400 bg-amber-50" : "border-slate-300 bg-white"}`}
                  >
                    <option value="">Choose…</option>
                    {(Object.keys(CLASS_LABEL) as Asset[]).map((a) => (
                      <option key={a} value={a}>
                        {CLASS_LABEL[a]}
                      </option>
                    ))}
                  </select>
                  <button type="button" onClick={() => setOthers((all) => all.filter((x) => x.id !== o.id))} className="text-xs font-semibold text-slate-500 hover:text-red-700" aria-label={`Remove ${o.label}`}>
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        {(valued.length > 0 || otherRows.length > 0) && (
          <div className="space-y-2.5 rounded-lg border border-blue-200 bg-blue-50/50 p-3">
            <p className="text-sm text-slate-800">
              <span className="font-semibold">Equity {inr(totals.equity)}</span> · <span className="font-semibold">Debt {inr(totals.debt)}</span> ·{" "}
              <span className="font-semibold">Gold {inr(totals.gold)}</span>
              {unplaced > 0 && <span className="text-amber-800"> · {inr(unplaced)} not placed yet</span>}
            </p>
            {unplaced > 0 && (
              <p className="text-xs text-amber-900">
                Some items are not placed yet. Hybrid funds and NPS hold both equity and debt, so choose where each should count in its &ldquo;Counts as&rdquo; list (or &ldquo;Choose…&rdquo; list for typed-in items).
              </p>
            )}
            {payout.length > 0 && (
              <p className="text-xs text-amber-900">
                {payout.map((r) => r.name).join("; ")}: this looks like a dividend / payout plan. Units are valued as if they were Growth units, so check the amount against your statement.
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => onApply(rounded, "replace")} disabled={!ready}>
                Replace the amounts above
              </Button>
              <Button variant="secondary" onClick={() => onApply(rounded, "add")} disabled={!ready}>
                Add to the amounts above
              </Button>
            </div>
            <p className="text-xs text-slate-600">
              Funds: units × the latest published price (Growth units assumed). Typed-in amounts are used as entered. No tax, exit load or platform charges are deducted. Prices are published once a day, so
              fund values are yesterday&apos;s close, not live quotes.
            </p>
          </div>
        )}
      </div>
    </details>
  );
}
