"use client";

import { useMemo } from "react";
import { inr, pct } from "@/lib/format";
import type { PlanResult, RetirementCheck } from "@/lib/types";
import Plot from "./Plot";
import { Card, Chip, Table, Td, Th } from "./ui";

const tone = (p: number) => (p <= 0.1 ? "green" : p <= 0.25 ? "amber" : "red");

function One({ c }: { c: RetirementCheck }) {
  const exact = c.rows.find((r) => r.corpus_share === 1) ?? c.rows[0];
  const w = c.weights;

  const ruinCurve = useMemo(
    () => [
      {
        x: c.rows.map((r) => r.corpus_share * 100),
        y: c.rows.map((r) => r.ruin_prob * 100),
        type: "scatter",
        mode: "lines+markers",
        name: "Chance of running out",
        line: { color: "#2563eb", width: 2.5 },
        marker: { size: 7, color: c.rows.map((r) => (r.ruin_prob <= 0.1 ? "#10b981" : r.ruin_prob <= 0.25 ? "#f59e0b" : "#ef4444")) },
        hovertemplate: "%{x:.0f}% of the target corpus: %{y:.1f}% chance the money runs out<extra></extra>",
      },
    ],
    [c.rows],
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 p-3.5 text-sm text-slate-800">
        <Chip tone={tone(exact.ruin_prob)}>{pct(exact.ruin_prob)} chance of running out</Chip>
        <span>
          <strong>{c.goal}:</strong> A corpus of <strong>{inr(c.model_corpus)}</strong> at age {c.age}, which is what this goal aims for, supports {inr(c.withdrawal)}/yr in today&apos;s money; in{" "}
          {pct(exact.ruin_prob)} of simulated lives it depletes before death
          {exact.ruin_age_median ? ` (median age ~${Math.round(exact.ruin_age_median)})` : ""}.
        </span>
      </div>
      <p className="text-sm text-slate-800">
        {c.share_for_90 !== null && Number.isFinite(c.share_for_90) ? (
          <>
            For <strong>90%</strong> survival confidence: aim for <strong>{pct(c.share_for_90)}</strong> ({inr(c.corpus_for_90)}); for <strong>95%</strong>: about{" "}
            <strong>{pct(c.share_for_95 ?? 0)}</strong> ({inr(c.corpus_for_95)}).
          </>
        ) : (
          <>No corpus size within the tested range gives a 90% chance of lasting at this withdrawal rate.</>
        )}
      </p>
      <div className="grid gap-4 lg:grid-cols-2">
        <Plot
          height={240}
          label={`Ruin probability by corpus size for ${c.goal}`}
          data={ruinCurve}
          layout={{
            margin: { l: 52, r: 16, t: 12, b: 46 },
            xaxis: { title: { text: "Corpus (% of the target)" }, ticksuffix: "%" },
            yaxis: { title: { text: "Chance the money runs out (%)" }, rangemode: "tozero", ticksuffix: "%" },
            showlegend: false,
            shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 10, y1: 10, line: { color: "#10b981", dash: "dot", width: 1.5 } }],
          }}
        />
        <Table caption={`Chance the money runs out, by corpus size (${c.goal})`}>
          <thead>
            <tr>
              <Th>Share of target</Th>
              <Th align="right">Amount</Th>
              <Th align="right">Money runs out</Th>
              <Th align="right">Typical age it runs out</Th>
              <Th align="right">Left at the end (today&apos;s ₹)</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {c.rows.map((r) => (
              <tr key={r.corpus_share} className={r.corpus_share === 1 ? "bg-blue-50/50" : "hover:bg-slate-50/70"}>
                <Td strong>{pct(r.corpus_share)}</Td>
                <Td align="right">{inr(r.corpus)}</Td>
                <Td align="right">
                  <span className={r.ruin_prob <= 0.1 ? "font-semibold text-emerald-700" : r.ruin_prob <= 0.25 ? "font-semibold text-amber-700" : "font-semibold text-red-700"}>
                    {pct(r.ruin_prob)}
                  </span>
                </Td>
                <Td align="right">{r.ruin_age_median ? Math.round(r.ruin_age_median) : "–"}</Td>
                <Td align="right">{inr(r.median_end_real)}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </div>
      <p className="text-xs text-slate-500">
        {c.paths.toLocaleString()} simulated retirements at {pct(w.equity)} equity, {pct(w.debt)} debt, {pct(w.gold)} gold (rebalanced yearly), inflation-linked withdrawals, India SRS life table (expected {c.expected_life_years.toFixed(1)} remaining years at {c.age}).
      </p>
    </div>
  );
}

/** Does the retirement corpus last until death? A simulation of the retirement years, shown next to the plan. */
export default function RetirementCard({ result }: { result: PlanResult }) {
  const checks = result.retirement_check;
  if (!checks || checks.length === 0) return null;
  return (
    <Card title="Does the retirement corpus last?" subtitle="Tests the corpus this goal aims for, not what your plan is on track to build. 2,000 simulated retirements with random lifespans and historical returns.">
      <div className="space-y-6">
        {checks.map((c) => (
          <One key={c.goal} c={c} />
        ))}
      </div>
    </Card>
  );
}
