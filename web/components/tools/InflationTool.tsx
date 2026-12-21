"use client";

import { useMemo, useState } from "react";
import { inr, pct } from "@/lib/format";
import Plot from "../Plot";
import { Card, Chip, MoneyField, RangeField, Stat } from "../ui";

const BENCHMARKS = [
  { id: "general", label: "General CPI (~5.5%)", rate: 0.055, note: "Everyday household living expenses" },
  { id: "housing", label: "Housing (~6.5%)", rate: 0.065, note: "Urban home prices & construction" },
  { id: "education", label: "Education (~9.0%)", rate: 0.09, note: "College tuition & private schooling" },
  { id: "health", label: "Healthcare (~10.5%)", rate: 0.105, note: "Hospitalisation & medical costs" },
] as const;

const LAKH = 1e5;

export default function InflationTool() {
  const [costToday, setCostToday] = useState(1_000_000);
  const [years, setYears] = useState(10);
  const [rate, setRate] = useState(0.09);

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
        subtitle="Indian education and medical costs compound much faster than general CPI. See what today's cost turns into — and why idle cash falls behind."
      >
        <div className="mb-4 flex flex-wrap gap-2">
          {BENCHMARKS.map((b) => (
            <button
              key={b.id}
              type="button"
              onClick={() => setRate(b.rate)}
              className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                Math.abs(rate - b.rate) < 0.001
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
          <RangeField label="Inflation rate" value={rate} onChange={setRate} min={0.03} max={0.14} step={0.005} formatValue={(v) => `${(v * 100).toFixed(1)}%`} />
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
        subtitle="Nominal rupees over time. Notice how quickly high-inflation goals outpace a savings account."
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
