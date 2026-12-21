"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { simulateLoanPrepay } from "@/lib/calculators";
import { stageHandoff } from "@/lib/flow";
import { inr, pct } from "@/lib/format";
import Plot from "../Plot";
import { Button, Card, Chip, MoneyField, RangeField, Stat } from "../ui";

const LAKH = 1e5;

export default function LoanPrepayTool() {
  const router = useRouter();
  const [loanName, setLoanName] = useState("Home loan");
  const [principal, setPrincipal] = useState(4_000_000);
  const [rate, setRate] = useState(0.0875);
  const [years, setYears] = useState(20);
  const [extraMonthly, setExtraMonthly] = useState(5_000);
  const [extraYearly, setExtraYearly] = useState(50_000);
  const [investReturn, setInvestReturn] = useState(0.10);

  const safeP = Number.isFinite(principal) && principal > 0 ? principal : 100_000;
  const safeExtraM = Number.isFinite(extraMonthly) && extraMonthly >= 0 ? extraMonthly : 0;
  const safeExtraY = Number.isFinite(extraYearly) && extraYearly >= 0 ? extraYearly : 0;

  const res = useMemo(
    () =>
      simulateLoanPrepay({
        principal: safeP,
        annualRate: rate,
        years,
        extraMonthly: safeExtraM,
        extraYearly: safeExtraY,
        investReturnPostTax: investReturn,
      }),
    [safeP, rate, years, safeExtraM, safeExtraY, investReturn],
  );

  const chartData = useMemo(
    () => [
      {
        x: res.schedule.map((r) => `Yr ${r.year}`),
        y: res.schedule.map((r) => r.baseBalance / LAKH),
        name: "Original loan balance",
        type: "scatter",
        mode: "lines",
        line: { color: "#94a3b8", width: 2.5, dash: "dash" },
        hovertemplate: "%{x}: ₹%{y:.2f} lakh<extra>original</extra>",
      },
      {
        x: res.schedule.map((r) => `Yr ${r.year}`),
        y: res.schedule.map((r) => r.prepayBalance / LAKH),
        name: "With prepayments",
        type: "scatter",
        mode: "lines",
        fill: "tonexty",
        fillcolor: "rgba(16,185,129,0.14)",
        line: { color: "#059669", width: 3 },
        hovertemplate: "%{x}: ₹%{y:.2f} lakh<extra>with prepay</extra>",
      },
    ],
    [res.schedule],
  );

  const investGain = Math.max(0, res.investCorpusAtPrepayEnd - res.totalExtraPutIn);
  const prepayBetter = rate >= investReturn;

  return (
    <div className="space-y-5">
      <Card
        title="Loan Prepayment vs. Invest Lab"
        subtitle="See how extra monthly payments or an annual bonus cut years off your loan — and whether investing the surplus instead beats the loan rate."
      >
        <div className="mb-4 flex flex-wrap gap-2">
          {[
            { name: "Home loan", label: "Home Loan (₹40L @ 8.75%)", p: 4_000_000, r: 0.0875, y: 20 },
            { name: "Education loan", label: "Education Loan (₹15L @ 10.5%)", p: 1_500_000, r: 0.105, y: 10 },
            { name: "Car loan", label: "Car Loan (₹10L @ 9.2%)", p: 1_000_000, r: 0.092, y: 7 },
          ].map((x) => (
            <button
              key={x.label}
              type="button"
              onClick={() => {
                setLoanName(x.name);
                setPrincipal(x.p);
                setRate(x.r);
                setYears(x.y);
              }}
              className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
            >
              {x.label}
            </button>
          ))}
        </div>
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          <MoneyField label="Loan principal" value={principal} onChange={setPrincipal} />
          <RangeField label="Interest rate" value={rate} onChange={setRate} min={0.05} max={0.18} step={0.0025} formatValue={(v) => `${(v * 100).toFixed(2)}%`} />
          <RangeField label="Loan tenure" value={years} onChange={setYears} min={1} max={30} step={1} formatValue={(v) => `${v} yrs`} />
          <MoneyField label="Extra paid every month" value={extraMonthly} onChange={setExtraMonthly} />
          <MoneyField label="Extra paid once a year (bonus)" value={extraYearly} onChange={setExtraYearly} />
          <RangeField
            label="Post-tax investment return (if invested instead)"
            value={investReturn}
            onChange={setInvestReturn}
            min={0.04}
            max={0.15}
            step={0.005}
            formatValue={(v) => `${(v * 100).toFixed(1)}%`}
          />
        </div>
      </Card>

      <div className={`rounded-2xl border p-5 ${prepayBetter ? "border-emerald-300 bg-emerald-50/80" : "border-blue-200 bg-blue-50/80"}`}>
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-lg font-bold text-slate-900">
            {prepayBetter
              ? `Guaranteed ${pct(rate, 2)} loan return beats ${pct(investReturn, 1)} post-tax investing`
              : `Investing surplus at ${pct(investReturn, 1)} outpaces ${pct(rate, 2)} loan interest`}
          </h2>
          <Chip tone={prepayBetter ? "green" : "blue"}>{prepayBetter ? "Prepaying wins mathematically" : "Investing wins on average"}</Chip>
        </div>
        <p className="mt-1.5 text-sm text-slate-700">
          Prepaying clears the loan <strong>{Math.floor(res.monthsSaved / 12)}y {res.monthsSaved % 12}m early</strong> and guarantees{" "}
          <strong>{inr(res.interestSaved)}</strong> saved in interest. Investing the same {inr(res.totalExtraPutIn)} at{" "}
          {pct(investReturn, 1)} post-tax over the full tenure would compound to <strong>{inr(res.investCorpusAtPrepayEnd)}</strong> (gain{" "}
          {inr(investGain)}), though market returns carry volatility whereas loan savings are risk-free.
        </p>
      </div>

      <p role="note" className="rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm text-slate-700">
        <strong>This compares at one fixed return.</strong> Real returns swing, so the loan can win in some futures and lose in others.{" "}
        <Link href="/decide?tab=prepay" className="font-semibold text-blue-700 underline underline-offset-2 hover:text-blue-900">
          See how often investing wins, from 4,000 simulated futures
        </Link>
        .
      </p>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Regular monthly EMI" value={inr(res.baseEmi)} hint={`for ${years} years`} />
        <Stat label="Interest saved" value={inr(res.interestSaved)} hint={`down from ${inr(res.baseTotalInterest)}`} tone="green" />
        <Stat
          label="Time shaved off loan"
          value={`${Math.floor(res.monthsSaved / 12)}y ${res.monthsSaved % 12}m`}
          hint={`${res.monthsSaved} months faster`}
          tone="blue"
        />
        <Stat label="New total interest" value={inr(res.prepayTotalInterest)} hint={`paid off in ${(res.prepayMonths / 12).toFixed(1)} yrs`} />
      </div>

      <Card
        title="Outstanding loan balance over time"
        subtitle="Green shaded area shows debt eliminated early by your prepayments."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <input
              aria-label="Loan name for Full Planner"
              value={loanName}
              maxLength={40}
              onChange={(e) => setLoanName(e.target.value)}
              className="w-32 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
            />
            <Button
              variant="primary"
              className="!px-3 !py-1.5 !text-xs"
              onClick={() => {
                stageHandoff({
                  kind: "add_loan",
                  source: "Loan Prepayment Lab",
                  summary: `Added loan “${loanName.trim() || "Loan"}” (${inr(res.baseEmi)}/mo for ${years} yrs)`,
                  loan: {
                    name: loanName.trim() || "Loan",
                    monthly_emi: Math.round(res.baseEmi),
                    years_left: years,
                  },
                });
                router.push("/plan?handoff=1");
              }}
            >
              Add loan EMI to Full Plan →
            </Button>
          </div>
        }
      >
        <Plot
          height={310}
          data={chartData}
          label="Loan amortization balance with and without prepayment"
          layout={{ yaxis: { title: { text: "Remaining principal (₹ lakh)" } }, margin: { l: 60, r: 16, t: 12, b: 68 } }}
        />
      </Card>
    </div>
  );
}
