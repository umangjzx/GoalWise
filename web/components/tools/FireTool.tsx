"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { simulateFire } from "@/lib/calculators";
import { stageHandoff } from "@/lib/flow";
import { inr, pct } from "@/lib/format";
import Plot from "../Plot";
import { Button, Card, Chip, MoneyField, RangeField, SegmentedControl, Stat } from "../ui";

const LAKH = 1e5;

export default function FireTool() {
  const router = useRouter();
  const [age, setAge] = useState(30);
  const [monthlyExpenses, setMonthlyExpenses] = useState(60_000);
  const [currentCorpus, setCurrentCorpus] = useState(1_200_000);
  const [monthlySavings, setMonthlySavings] = useState(45_000);
  const [stepUp, setStepUp] = useState(0.08);
  const [preReturn, setPreReturn] = useState(0.11);
  const [postReturn, setPostReturn] = useState(0.08);
  const [inflation, setInflation] = useState(0.06);
  const [swr, setSwr] = useState(0.035);
  const [style, setStyle] = useState<"lean" | "standard" | "fat">("standard");

  const mult = style === "lean" ? 0.8 : style === "fat" ? 1.5 : 1.0;

  const res = useMemo(
    () =>
      simulateFire({
        age,
        monthlyExpenses: Number.isFinite(monthlyExpenses) && monthlyExpenses > 0 ? monthlyExpenses : 10_000,
        currentCorpus: Number.isFinite(currentCorpus) && currentCorpus >= 0 ? currentCorpus : 0,
        monthlySavings: Number.isFinite(monthlySavings) && monthlySavings >= 0 ? monthlySavings : 0,
        stepUp,
        preRetireReturn: preReturn,
        postRetireReturn: postReturn,
        inflation,
        swr,
        multiplier: mult,
      }),
    [age, monthlyExpenses, currentCorpus, monthlySavings, stepUp, preReturn, postReturn, inflation, swr, mult],
  );

  const chartData = useMemo(
    () => [
      {
        x: res.trajectory.map((r) => `Age ${r.age}`),
        y: res.trajectory.map((r) => r.corpusReal / LAKH),
        name: "Projected portfolio (today's ₹)",
        type: "scatter",
        mode: "lines",
        fill: "tozeroy",
        fillcolor: "rgba(37,99,235,0.14)",
        line: { color: "#2563eb", width: 3 },
        hovertemplate: "%{x}: ₹%{y:.1f} lakh<extra>portfolio</extra>",
      },
      {
        x: res.trajectory.map((r) => `Age ${r.age}`),
        y: res.trajectory.map((r) => r.fireTargetReal / LAKH),
        name: "FIRE target (today's ₹)",
        type: "scatter",
        mode: "lines",
        line: { color: "#059669", width: 2, dash: "dot" },
        hovertemplate: "%{x}: ₹%{y:.1f} lakh<extra>FIRE target</extra>",
      },
    ],
    [res.trajectory],
  );

  const coastReached = currentCorpus >= res.coastFireToday;

  return (
    <div className="space-y-5">
      <Card
        title="India FIRE & Financial Independence Stress-Tester"
        subtitle="Find your FIRE corpus, Coast-FIRE milestone, and when your portfolio can sustain inflation-linked withdrawals to age 90."
        action={
          <SegmentedControl
            label="FIRE lifestyle"
            value={style}
            onChange={setStyle}
            options={[
              { value: "lean", label: "Lean (0.8×)" },
              { value: "standard", label: "Standard (1×)" },
              { value: "fat", label: "Fat (1.5×)" },
            ]}
          />
        }
      >
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          <RangeField label="Current age" value={age} onChange={setAge} min={20} max={60} step={1} formatValue={(v) => `${v} yrs`} />
          <MoneyField label="Current monthly expenses" value={monthlyExpenses} onChange={setMonthlyExpenses} />
          <MoneyField label="Current invested wealth" value={currentCorpus} onChange={setCurrentCorpus} />
          <MoneyField label="Monthly savings added" value={monthlySavings} onChange={setMonthlySavings} />
          <RangeField
            label="Annual savings step-up"
            value={stepUp}
            onChange={setStepUp}
            min={0}
            max={0.2}
            step={0.01}
            formatValue={(v) => `${(v * 100).toFixed(0)}% / yr`}
          />
          <RangeField
            label="Safe Withdrawal Rate (SWR)"
            value={swr}
            onChange={setSwr}
            min={0.025}
            max={0.05}
            step={0.0025}
            formatValue={(v) => `${(v * 100).toFixed(2)}% (${(1 / v).toFixed(0)}×)`}
          />
          <RangeField label="Pre-retirement return" value={preReturn} onChange={setPreReturn} min={0.07} max={0.14} step={0.005} formatValue={(v) => `${(v * 100).toFixed(1)}%`} />
          <RangeField label="Post-retirement return" value={postReturn} onChange={setPostReturn} min={0.05} max={0.11} step={0.005} formatValue={(v) => `${(v * 100).toFixed(1)}%`} />
          <RangeField label="Inflation" value={inflation} onChange={setInflation} min={0.04} max={0.09} step={0.005} formatValue={(v) => `${(v * 100).toFixed(1)}%`} />
        </div>
      </Card>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="Your FIRE number (today's ₹)"
          value={inr(res.fireNumberToday)}
          hint={`${(1 / swr).toFixed(1)}× annual expenses`}
          tone="blue"
        />
        <Stat
          label="Estimated FIRE age"
          value={res.fireAge !== null ? `Age ${res.fireAge}` : "After 90"}
          hint={res.yearsToFire !== null ? `in ${res.yearsToFire} years` : "increase savings or lower expenses"}
          tone={res.fireAge !== null && res.fireAge <= 55 ? "green" : "amber"}
        />
        <Stat
          label="Coast FIRE number (by 60)"
          value={inr(res.coastFireToday)}
          hint={coastReached ? "Already achieved!" : `${inr(Math.max(0, res.coastFireToday - currentCorpus))} more needed`}
          tone={coastReached ? "green" : "slate"}
        />
        <Stat
          label="Nominal corpus at FIRE"
          value={res.yearsToFire !== null ? inr(res.fireNumberToday * Math.pow(1 + inflation, res.yearsToFire)) : "–"}
          hint={res.yearsToFire !== null ? `at ${pct(inflation, 1)} inflation` : undefined}
        />
      </div>

      <Card
        title="Accumulation & retirement drawdown trajectory (real ₹)"
        subtitle="Deterministic path in today's purchasing power. Use the Full Planner for Monte Carlo lifetime & market sequence risk."
        action={
          <Button
            variant="primary"
            className="!px-3.5 !py-1.5 !text-xs"
            onClick={() => {
              const targetAge = Math.min(85, Math.max(age + 1, res.fireAge ?? 60));
              stageHandoff({
                kind: "set_retirement",
                source: "FIRE Stress-Tester",
                summary: `Updated household age ${age}, corpus ${inr(currentCorpus)}, and Retirement at age ${targetAge}`,
                age,
                monthlyExpenses,
                surplus: monthlySavings * 12,
                stepUp,
                currentCorpus,
                retireAge: targetAge,
                annualWithdrawalToday: monthlyExpenses * 12 * mult,
              });
              router.push("/plan?handoff=1");
            }}
          >
            Stress-test in Full Planner →
          </Button>
        }
      >
        <Plot
          height={320}
          data={chartData}
          label="Real wealth accumulation and retirement drawdown to age 90"
          layout={{ yaxis: { title: { text: "Portfolio (₹ lakh, today's ₹)" } }, margin: { l: 60, r: 16, t: 12, b: 68 } }}
        />
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-600">
          <Chip tone={coastReached ? "green" : "slate"}>{coastReached ? "Coast FIRE unlocked" : "Building toward Coast FIRE"}</Chip>
          <span>
            Note: In India, higher inflation (6%) and long retirements mean 3.0%–3.5% SWR is safer than the US 4% rule.
          </span>
        </div>
      </Card>
    </div>
  );
}
