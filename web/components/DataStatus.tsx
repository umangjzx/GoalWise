"use client";

import { useEffect, useState } from "react";
import { getDefaults } from "@/lib/api";
import { RATES } from "@/lib/rates";
import type { Defaults } from "@/lib/types";

const STATUS = {
  official: { label: "Official page", cls: "bg-emerald-50 text-emerald-800 ring-emerald-200" },
  secondary: { label: "News or advice site", cls: "bg-amber-50 text-amber-900 ring-amber-200" },
  assumption: { label: "Our assumption", cls: "bg-slate-100 text-slate-700 ring-slate-200" },
} as const;

const month = (m: string | null | undefined) => (m ? new Date(`${m}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" }) : "not available");
const stamp = (t: string | null | undefined) => (t ? new Date(t).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : null);
const day = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

/** What the numbers rest on: the dates of the simulation data, and each rate with its source and how it was confirmed. */
export default function DataStatus() {
  const [d, setD] = useState<Defaults | null>(null);
  useEffect(() => {
    getDefaults().then(setD).catch(() => setD(null));
  }, []);
  const stale = new Set(d?.stale_rates ?? []);
  return (
    <div className="space-y-4">
      <ul className="list-disc space-y-1 pl-5">
        <li>
          Market returns run to <strong>{month(d?.data_as_of?.returns_to)}</strong> and inflation to <strong>{month(d?.data_as_of?.inflation_to)}</strong>
          {d ? "" : " (start the API to see the dates)"}.
        </li>
        {d?.data_as_of?.version && (
          <li>
            Data version <code className="rounded bg-slate-100 px-1 text-xs">{d.data_as_of.version}</code>
            {stamp(d.data_as_of.refreshed_at) ? `, refreshed ${stamp(d.data_as_of.refreshed_at)}` : ""}
            {stamp(d.data_as_of.checked_at) && d.data_as_of.checked_at !== d.data_as_of.refreshed_at ? `, last checked ${stamp(d.data_as_of.checked_at)}` : ""}. Market returns come
            from fund price histories and are refreshed monthly; inflation tables are loaded by hand, so they can end earlier.
            {d.data_as_of.restart_needed && <span className="ml-1 rounded bg-amber-50 px-1 text-amber-900">newer data is on disk; restart the API to use it</span>}
          </li>
        )}
        <li>
          Life expectancy: <strong>{d?.data_as_of?.life_table ?? "ORGI SRS 2020-24"}</strong> (all people in India, not adjusted for sex or health).
        </li>
        <li>Rates and tax rules below were last confirmed on the dates shown. Tax rules can change in the February Budget.</li>
      </ul>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[34rem] border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-slate-200 text-slate-500">
              <th className="py-1.5 pr-3 font-semibold">Rate or rule</th>
              <th className="py-1.5 pr-3 font-semibold">Value</th>
              <th className="py-1.5 pr-3 font-semibold">Applies to</th>
              <th className="py-1.5 pr-3 font-semibold">Confirmed</th>
              <th className="py-1.5 font-semibold">How</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(RATES).map(([k, e]) => {
              const s = STATUS[e.status];
              const value = e.value < 1 ? `${parseFloat((e.value * 100).toFixed(2))}%` : e.value >= 1000 ? `₹${e.value.toLocaleString("en-IN")}` : String(e.value);
              return (
                <tr key={k} className="border-b border-slate-100 align-top">
                  <td className="py-2 pr-3 text-slate-800">
                    {"url" in e && e.url ? (
                      <a href={e.url} target="_blank" rel="noreferrer" className="font-medium underline decoration-slate-300 underline-offset-2 hover:text-blue-700">
                        {e.label}
                      </a>
                    ) : (
                      e.label
                    )}
                  </td>
                  <td className="py-2 pr-3 font-semibold tabular-nums text-slate-900">{value}</td>
                  <td className="py-2 pr-3 text-slate-600">{e.period}</td>
                  <td className="py-2 pr-3 whitespace-nowrap text-slate-600">
                    {day(e.as_of)}
                    {stale.has(k) && <span className="ml-1 rounded bg-red-50 px-1 text-red-700">review due</span>}
                  </td>
                  <td className="py-2">
                    <span className={`inline-block rounded-full px-2 py-0.5 font-medium ring-1 ${s.cls}`}>{s.label}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-slate-500">
        &quot;News or advice site&quot; means the issuing body&apos;s own page could not be read when checked. Confirm those with the source or a tax adviser before relying on them.
      </p>
    </div>
  );
}
