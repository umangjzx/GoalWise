"use client";

import { useMemo } from "react";
import { inr, pct } from "@/lib/format";
import type { PlanResult } from "@/lib/types";
import Plot from "./Plot";
import { Card, Chip, Table, Td, Th } from "./ui";

const LAKH = 1e5;

/** What loans, accounts, pay changes and the emergency fund did to the plan: money available by year and the reserve status. */
export default function CashflowCard({ result }: { result: PlanResult }) {
  const cf = result.cashflow;
  const rows = useMemo(() => (cf ? cf.years.map((y, i) => ({ y, usual: cf.usual_surplus[i], avail: cf.investable[i] })) : []), [cf]);
  const changed = rows.some((r) => Math.abs((r.usual ?? 0) - (r.avail ?? 0)) > 1);

  const chartData = useMemo(() => {
    if (!cf || !changed) return null;
    const x = rows.map((r) => (r.y === 0 ? "Now" : `Yr ${r.y}`));
    return [
      {
        type: "bar",
        name: "Without adjustments",
        x,
        y: rows.map((r) => (r.usual ?? 0) / LAKH),
        marker: { color: "#cbd5e1" },
        hovertemplate: "%{x}: ₹%{y:.2f} lakh<extra>baseline</extra>",
      },
      {
        type: "bar",
        name: "Available to invest",
        x,
        y: rows.map((r) => (r.avail ?? 0) / LAKH),
        marker: { color: "#2563eb" },
        hovertemplate: "%{x}: ₹%{y:.2f} lakh<extra>investable</extra>",
      },
    ];
  }, [cf, changed, rows]);

  if (!cf) return null;
  const em = cf.emergency;

  return (
    <Card title="Loans, accounts & emergency fund" subtitle="How pre-committed cashflows adjust your yearly investable surplus.">
      {em && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 p-3.5 text-sm text-slate-800">
          <Chip tone={em.covered_now && em.worst_cover >= 0.95 ? "green" : em.covered_now ? "amber" : "red"}>
            {em.covered_now && em.worst_cover >= 0.95 ? "Emergency fund held" : em.covered_now ? "Held today, dips later" : "Not fully held today"}
          </Chip>
          <span>
            Reserve of <strong>{inr(em.reserve)}</strong> in today&apos;s prices; <strong>{inr(em.held_now)}</strong> in debt now. Weakest future cover{" "}
            <strong>{pct(em.worst_cover)}</strong>, mean <strong>{pct(em.mean_cover)}</strong>.
          </span>
        </div>
      )}
      {(cf.loans.length > 0 || cf.accounts.length > 0 || cf.income_changes.length > 0) && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-700">
          {cf.loans.map((l) => (
            <li key={l.name}>
              <strong>{l.name}:</strong> {inr(l.per_year)}/yr for {l.years} years subtracted from investable surplus.
            </li>
          ))}
          {cf.accounts.map((a) => (
            <li key={a.name}>
              <strong>{a.name}:</strong> ~{inr(a.payout)} arrives in year {a.payout_year}
              {a.payout_share < 1 ? ` (${pct(a.payout_share)} of balance)` : ""}
              {a.from_surplus ? " (funded from surplus)." : " (pre-deducted from pay)."}
            </li>
          ))}
          {cf.income_changes.map((c, i) => (
            <li key={i}>
              Pay change: {pct(c.factor)} of usual surplus {c.to_year ? `from year ${c.from_year} to year ${c.to_year - 1}` : `from year ${c.from_year} onward`}.
            </li>
          ))}
        </ul>
      )}
      {chartData && (
        <div className="mt-4">
          <Plot
            data={chartData}
            height={250}
            label="Bar chart of investable surplus by year"
            layout={{ barmode: "group", yaxis: { title: { text: "₹ lakh / year" } }, margin: { l: 56, r: 16, t: 12, b: 64 } }}
          />
        </div>
      )}
      {changed && (
        <div className="mt-3 max-h-72 overflow-auto">
          <Table caption="Money you can invest each year">
            <thead>
              <tr>
                <Th>Year</Th>
                <Th align="right">Without adjustments</Th>
                <Th align="right">Available to invest</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr key={r.y} className="hover:bg-slate-50/70">
                  <Td>{r.y === 0 ? "Now" : `Year ${r.y}`}</Td>
                  <Td align="right">{inr(r.usual ?? 0)}</Td>
                  <Td align="right" strong>
                    {inr(r.avail ?? 0)}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      )}
    </Card>
  );
}
