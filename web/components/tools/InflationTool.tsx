"use client";

import { useMemo, useState } from "react";
import { inr, pct } from "@/lib/format";
import Plot from "../Plot";
import { Card, Chip, MoneyField, RangeField, Stat } from "../ui";

// Average yearly change in the official MoSPI CPI over FY2013 to FY2025 (docs_phase3/eda_results.json), except the stress test.
const BENCHMARKS = [
  { id: "general", label: "General CPI (5.0%)", rate: 0.05, note: "Official CPI, all items" },
  { id: "education", label: "Education (5.0%)", rate: 0.05, note: "Official CPI, education group" },
  { id: "housing", label: "Housing (5.0%)", rate: 0.05, note: "Official CPI, housing group. This is not a home-price index" },
  { id: "health", label: "Healthcare (5.3%)", rate: 0.053, note: "Official CPI, health group" },
  { id: "stress", label: "Stress test (9.0%)", rate: 0.09, note: "An assumption, not data: try it if your college or hospital costs rise faster than the average" },
] as const;

const LAKH = 1e5;

export default function InflationTool() {
  const [costToday, setCostToday] = useState(1_000_000);
  const [years, setYears] = useState(10);
  const [rate, setRate] = useState(0.05);
  const [preset, setPreset] = useState<string | null>("education");

  const safeCost = Number.isFinite(costToday) && costToday > 0 ? costToday : 100_000;
  const futureCost = safeCost * Math.pow(1 + rate, years);
  const idleCashReal = safeCost * Math.pow(1.03 / (1 + rate), years);
  const fdReal = safeCost * Math.pow(1.052 / (1 + rate), years); // ~7% FD post-25% tax
  const eqReal = safeCost * Math.pow(1.11 / (1 + rate), years);

  const chartData = useMemo(() => {
    const xs = Array.from({ length: years + 1 }, (_, i) => `Yr ${i}`);
    return [
      {
        x: xs,
        y: xs.map((_, y) => (safeCost * Math.pow(1 + rate, y)) / LAKH),
        name: "Future cost of the goal",
        type: "scatter",
        mode: "lines+markers",
        line: { color: "#dc2626", width: 3 },
        hovertemplate: "%{x}: ₹%{y:.2f} lakh<extra>goal cost</extra>",
      },
      {
        x: xs,
        y: xs.map((_, y) => (safeCost * Math.pow(1.03, y)) / LAKH),
        name: "Money kept in 3% savings account",
        type: "scatter",
        mode: "lines",
        line: { color: "#64748b", width: 2, dash: "dash" },
        hovertemplate: "%{x}: ₹%{y:.2f} lakh<extra>savings a/c</extra>",
      },
      {
        x: xs,
        y: xs.map((_, y) => (safeCost * Math.pow(1.11, y)) / LAKH),
        name: "Invested at 11% (illustrative equity)",
        type: "scatter",
        mode: "lines",
        line: { color: "#2563eb", width: 2.5 },
        hovertemplate: "%{x}: ₹%{y:.2f} lakh<extra>11% growth</extra>",
      },
    ];
  }, [safeCost, rate, years]);

  return (
    <div className="space-y-5">
      <Card
        title="Goal-Specific Inflation & Purchasing Power Lab"
        subtitle="See what today's cost turns into, and why idle cash falls behind. The presets are official CPI averages for FY2013 to FY2025; your own college or hospital costs may rise faster, so try the stress test too."
      >
        <div className="mb-4 flex flex-wrap gap-2">
          {BENCHMARKS.map((b) => (
            <button
              key={b.id}
              type="button"
              aria-pressed={preset === b.id}
              onClick={() => {
                setRate(b.rate);
                setPreset(b.id);
              }}
              className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                preset === b.id
                  ? "border-blue-600 bg-blue-50 text-blue-800"
                  : "border-slate-200 bg-slate-50 text-slate-700 hover:border-slate-300"
              }`}
              title={b.note}
            >
              {b.label}
            </button>
          ))}
        </div>
        <div className="grid gap-5 sm:grid-cols-3">
          <MoneyField label="Cost in today's prices" value={costToday} onChange={setCostToday} />
          <RangeField label="Years until needed" value={years} onChange={setYears} min={1} max={30} step={1} formatValue={(v) => `${v} yrs`} />
          <RangeField label="Inflation rate" value={rate} onChange={(v) => { setRate(v); setPreset(null); }} min={0.03} max={0.14} step={0.001} formatValue={(v) => `${(v * 100).toFixed(1)}%`} />
        </div>
      </Card>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label={`Cost in ${years} years`} value={inr(futureCost)} hint={`${(futureCost / safeCost).toFixed(2)}× today's price`} tone="amber" />
        <Stat
          label="3% Savings A/C buying power"
          value={inr(idleCashReal)}
          hint={`${pct(idleCashReal / safeCost - 1)} real loss`}
          tone="slate"
        />
        <Stat
          label="Post-tax FD (5.2% net)"
          value={inr(fdReal)}
          hint={`${pct(fdReal / safeCost - 1)} real change`}
          tone="slate"
        />
        <Stat
          label="11% Portfolio buying power"
          value={inr(eqReal)}
          hint={`${pct(eqReal / safeCost - 1)} real gain`}
          tone="green"
        />
      </div>

      <Card
        title="Goal cost vs. where your money sits"
        subtitle="Nominal rupees over time. Notice how the cost of the goal pulls ahead of a savings account."
        action={<Chip tone="amber">{pct(rate, 1)} inflation</Chip>}
      >
        <Plot
          height={310}
          data={chartData}
          label="Goal cost inflation versus savings account and equity growth"
          layout={{ yaxis: { title: { text: "₹ lakh" } }, margin: { l: 58, r: 16, t: 12, b: 68 } }}
        />
      </Card>
    </div>
  );
}
