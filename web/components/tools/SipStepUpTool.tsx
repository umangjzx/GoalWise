"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { simulateSip, solveMonthlySipForTarget } from "@/lib/calculators";
import { stageHandoff } from "@/lib/flow";
import { inr, pct } from "@/lib/format";
import Plot from "../Plot";
import WhichTool from "../WhichTool";
import { Button, Card, Chip, MoneyField, Notice, RangeField, SegmentedControl, Stat, Table, Td, Th } from "../ui";

const LAKH = 1e5;

export default function SipStepUpTool() {
  const router = useRouter();
  const [goalName, setGoalName] = useState("Target corpus");
  const [mode, setMode] = useState<"forward" | "reverse">("forward");
  const [lump, setLump] = useState(100_000);
  const [monthly, setMonthly] = useState(15_000);
  const [targetToday, setTargetToday] = useState(5_000_000);
  const [years, setYears] = useState(12);
  const [stepUp, setStepUp] = useState(0.08);
  const [expectedReturn, setExpectedReturn] = useState(0.11);
  const [annualFee, setAnnualFee] = useState(0.005);
  const [inflation, setInflation] = useState(0.06);
  const [ltcgTax, setLtcgTax] = useState(true);
  const [viewBasis, setViewBasis] = useState<"real" | "nominal">("real");

  const safeYears = Math.max(1, Math.min(40, Math.round(years || 1)));
  const safeLump = Number.isFinite(lump) && lump >= 0 ? lump : 0;
  const safeTarget = Number.isFinite(targetToday) && targetToday > 0 ? targetToday : 0;

  const solvedMonthly = useMemo(() => {
    if (mode !== "reverse") return Number.isFinite(monthly) && monthly >= 0 ? monthly : 0;
    const futureTarget = safeTarget * Math.pow(1 + inflation, safeYears);
    return solveMonthlySipForTarget({
      targetNominal: futureTarget,
      lump: safeLump,
      stepUp,
      years: safeYears,
      netAnnualReturn: expectedReturn - annualFee,
    });
  }, [mode, monthly, safeTarget, inflation, safeYears, safeLump, stepUp, expectedReturn, annualFee]);

  const sim = useMemo(
    () =>
      simulateSip({
        lump: safeLump,
        monthly: solvedMonthly,
        stepUp,
        years: safeYears,
        annualReturn: expectedReturn,
        annualFee,
        inflation,
        ltcgTax,
      }),
    [safeLump, solvedMonthly, stepUp, safeYears, expectedReturn, annualFee, inflation, ltcgTax],
  );

  // Compare Direct (0.1%) vs Regular (1.2%) fee drag
  const directSim = useMemo(
    () =>
      simulateSip({
        lump: safeLump,
        monthly: solvedMonthly,
        stepUp,
        years: safeYears,
        annualReturn: expectedReturn,
        annualFee: 0.001,
        inflation,
        ltcgTax,
      }),
    [safeLump, solvedMonthly, stepUp, safeYears, expectedReturn, inflation, ltcgTax],
  );
  const regularSim = useMemo(
    () =>
      simulateSip({
        lump: safeLump,
        monthly: solvedMonthly,
        stepUp,
        years: safeYears,
        annualReturn: expectedReturn,
        annualFee: 0.012,
        inflation,
        ltcgTax,
      }),
    [safeLump, solvedMonthly, stepUp, safeYears, expectedReturn, inflation, ltcgTax],
  );

  const chartData = useMemo(() => {
    const x = sim.rows.map((r) => `Yr ${r.year}`);
    const vals = sim.rows.map((r) => (viewBasis === "real" ? r.realNet : r.nominalNet) / LAKH);
    const inv = sim.rows.map((r) => {
      const defl = viewBasis === "real" ? Math.pow(1 + inflation, r.year) : 1;
      return r.invested / defl / LAKH;
    });
    return [
      {
        x,
        y: inv,
        name: viewBasis === "real" ? "Put in (inflation-adjusted)" : "Total money put in",
        type: "scatter",
        mode: "lines",
        fill: "tozeroy",
        fillcolor: "rgba(148,163,184,0.22)",
        line: { color: "#64748b", width: 2, dash: "dash" },
        hovertemplate: "%{x}: ₹%{y:.2f} lakh<extra>put in</extra>",
      },
      {
        x,
        y: vals,
        name: viewBasis === "real" ? "Purchasing power (today's ₹)" : "Future rupees (nominal)",
        type: "scatter",
        mode: "lines+markers",
        fill: "tonexty",
        fillcolor: "rgba(37,99,235,0.16)",
        line: { color: "#2563eb", width: 3 },
        marker: { size: 5 },
        hovertemplate: "%{x}: ₹%{y:.2f} lakh<extra>portfolio</extra>",
      },
    ];
  }, [sim.rows, viewBasis, inflation]);

  return (
    <div className="space-y-5">
      <WhichTool where="sip" />
      <Card
        title="SIP, Step-Up & Reverse Goal Calculator"
        subtitle="Model compounding with annual salary step-ups, inflation erosion, expense ratios, and LTCG tax."
        action={
          <SegmentedControl
            label="Calculator mode"
            value={mode}
            onChange={setMode}
            options={[
              { value: "forward", label: "Wealth builder" },
              { value: "reverse", label: "Target → SIP needed" },
            ]}
          />
        }
      >
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          <MoneyField label="Initial lump sum" value={lump} onChange={setLump} />
          {mode === "forward" ? (
            <MoneyField label="Starting monthly SIP" value={monthly} onChange={setMonthly} />
          ) : (
            <MoneyField
              label="Goal target (in today's money)"
              value={targetToday}
              onChange={setTargetToday}
              hint={`Equals ${inr(safeTarget * Math.pow(1 + inflation, safeYears))} in year ${safeYears}`}
            />
          )}
          <RangeField label="Horizon" value={years} onChange={setYears} min={1} max={35} step={1} formatValue={(v) => `${v} yrs`} />
          <RangeField
            label="Annual SIP step-up"
            value={stepUp}
            onChange={setStepUp}
            min={0}
            max={0.25}
            step={0.01}
            formatValue={(v) => `${(v * 100).toFixed(0)}% / yr`}
          />
          <RangeField
            label="Expected annual return"
            value={expectedReturn}
            onChange={setExpectedReturn}
            min={0.05}
            max={0.16}
            step={0.005}
            formatValue={(v) => `${(v * 100).toFixed(1)}%`}
          />
          <RangeField
            label="Inflation rate"
            value={inflation}
            onChange={setInflation}
            min={0.03}
            max={0.12}
            step={0.005}
            formatValue={(v) => `${(v * 100).toFixed(1)}%`}
          />
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-4 border-t border-slate-100 pt-4 text-sm">
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex items-center gap-2 text-slate-700">
              <span className="font-medium">Fund fee:</span>
              <select
                value={annualFee}
                onChange={(e) => setAnnualFee(parseFloat(e.target.value))}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800"
              >
                <option value={0.001}>0.1% (Index Direct)</option>
                <option value={0.005}>0.5% (Active Direct)</option>
                <option value={0.012}>1.2% (Regular Plan)</option>
              </select>
            </label>
            <label className="flex items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={ltcgTax}
                onChange={(e) => setLtcgTax(e.target.checked)}
                className="size-4 rounded accent-blue-600"
              />
              <span>Apply 12.5% equity LTCG above ₹1.25L</span>
            </label>
          </div>
          <SegmentedControl
            label="Chart rupee basis"
            value={viewBasis}
            onChange={setViewBasis}
            options={[
              { value: "real", label: "Today's money (real)" },
              { value: "nominal", label: "Future rupees" },
            ]}
          />
        </div>
      </Card>

      {mode === "reverse" && (
        <Notice kind="info" title="Required starting monthly SIP">
          To reach <strong>{inr(safeTarget)}</strong> in today&apos;s purchasing power in <strong>{safeYears} years</strong> (stepping up{" "}
          <strong>{pct(stepUp)}/yr</strong>), start with <strong>{inr(solvedMonthly)}/month</strong> alongside your {inr(safeLump)} lump sum.
        </Notice>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Total invested" value={inr(sim.totalInvested)} hint={`over ${safeYears} years`} />
        <Stat
          label="After-tax value (today's ₹)"
          value={inr(sim.afterTaxReal)}
          hint={`${inr(sim.afterTaxNominal)} future rupees`}
          tone="blue"
        />
        <Stat
          label="Real wealth gain"
          value={inr(Math.max(0, sim.afterTaxNominal - sim.totalInvested))}
          hint={ltcgTax ? `after ~${inr(sim.taxPaid)} LTCG tax` : "before tax"}
          tone="green"
        />
        <Stat
          label="Direct vs Regular gap"
          value={inr(Math.max(0, directSim.nominalFinal - regularSim.nominalFinal))}
          hint="extra kept at 0.1% vs 1.2% fee"
          tone="amber"
        />
      </div>

      <Card
        title="Wealth compounding trajectory"
        subtitle={
          viewBasis === "real"
            ? "Values deflated by your inflation rate so you see actual future buying power."
            : "Nominal future rupees before adjusting for inflation."
        }
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Chip tone="blue">{pct(expectedReturn - annualFee, 1)} net return</Chip>
            <input
              aria-label="Goal name for Full Planner"
              value={goalName}
              maxLength={40}
              onChange={(e) => setGoalName(e.target.value)}
              className="w-36 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
              placeholder="Goal name"
            />
            <Button
              variant="primary"
              className="!px-3 !py-1.5 !text-xs"
              onClick={() => {
                const targetVal = Math.max(10_000, Math.round(mode === "reverse" ? safeTarget : sim.afterTaxReal));
                stageHandoff({
                  kind: "add_goal",
                  source: "SIP & Goal Calculator",
                  summary: `Added goal “${goalName.trim() || "Target corpus"}” (${inr(targetVal)} in ${safeYears} yrs)`,
                  goal: {
                    name: goalName.trim() || "Target corpus",
                    type: "FIXED",
                    target: targetVal,
                    year: safeYears,
                    inflation: "general",
                    priority: 2.5,
                    high_priority: true,
                  },
                  surplusHint: Math.round(solvedMonthly * 12),
                });
                router.push("/plan?handoff=1");
              }}
            >
              Add goal to Full Plan →
            </Button>
          </div>
        }
      >
        <Plot
          height={320}
          data={chartData}
          label="SIP wealth trajectory over time"
          layout={{ yaxis: { title: { text: "₹ lakh" } }, margin: { l: 58, r: 16, t: 12, b: 68 } }}
        />
      </Card>

      <Card title="Milestone snapshots">
        <Table caption="Year-by-year SIP milestones">
          <thead>
            <tr>
              <Th>Year</Th>
              <Th align="right">Total put in</Th>
              <Th align="right">Future value (net)</Th>
              <Th align="right">Today&apos;s buying power</Th>
              <Th align="right">Fee drag vs 0%</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {sim.rows
              .filter((r) => r.year > 0 && (r.year <= 5 || r.year % 5 === 0 || r.year === safeYears))
              .map((r) => (
                <tr key={r.year} className="hover:bg-slate-50/70">
                  <Td strong>Year {r.year}</Td>
                  <Td align="right">{inr(r.invested)}</Td>
                  <Td align="right">{inr(r.nominalNet)}</Td>
                  <Td align="right" strong>
                    {inr(r.realNet)}
                  </Td>
                  <Td align="right">{inr(r.feeDrag)}</Td>
                </tr>
              ))}
          </tbody>
        </Table>
      </Card>
    </div>
  );
}
