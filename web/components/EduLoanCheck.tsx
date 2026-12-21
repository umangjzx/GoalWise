"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { checkEducationLoan } from "@/lib/api";
import { stageHandoff } from "@/lib/flow";
import { inr, pct } from "@/lib/format";
import { useReveal } from "@/lib/useReveal";
import type { EduLoanResult, LoanTone } from "@/lib/types";
import AdviserCard from "./AdviserCard";
import FeedbackPrompt from "./FeedbackPrompt";
import Plot from "./Plot";
import { Button, Card, Chip, HelpTip, MoneyField, Notice, NumField, Stat, Table, Td, Th } from "./ui";

const TONE: Record<LoanTone, { chip: "green" | "amber" | "red"; head: string; box: string; text: string }> = {
  comfortable: {
    chip: "green",
    head: "Looks comfortable",
    box: "border-emerald-300 bg-emerald-50/80",
    text: "The EMI takes a manageable share of your pay, leaving room to save and live.",
  },
  stretched: {
    chip: "amber",
    head: "Possible, but tight",
    box: "border-amber-300 bg-amber-50/80",
    text: "The EMI takes a heavy share of your pay. It works only if salary growth stays on track.",
  },
  heavy: {
    chip: "red",
    head: "Too heavy at this starting salary",
    box: "border-red-300 bg-red-50/80",
    text: "The EMI exceeds 40% of take-home pay — above typical lender comfort limits.",
  },
};

export default function EduLoanCheck() {
  const router = useRouter();
  const [loan, setLoan] = useState(1_500_000);
  const [rate, setRate] = useState(0.105);
  const [study, setStudy] = useState(2);
  const [morat, setMorat] = useState(6);
  const [repay, setRepay] = useState(10);
  const [payDuring, setPayDuring] = useState(false);
  const [salary, setSalary] = useState(600_000);
  const [growth, setGrowth] = useState(0.07);
  const [extra, setExtra] = useState(0);
  const [taxRate, setTaxRate] = useState(0);
  const [procFee, setProcFee] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<EduLoanResult | null>(null);
  const resultsRef = useReveal<HTMLDivElement>(res);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const ok = (n: number, d = 0) => (Number.isFinite(n) ? n : d);
      setRes(
        await checkEducationLoan({
          loan_amount: loan,
          rate: ok(rate),
          study_years: Math.round(ok(study, 1)),
          moratorium_months: Math.round(ok(morat)),
          repay_years: Math.round(ok(repay, 1)),
          pay_interest_during_study: payDuring,
          starting_salary: salary,
          salary_growth: ok(growth),
          extra_monthly: ok(extra),
          tax_rate: ok(taxRate),
          processing_fee: ok(procFee),
        }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const v = res ? TONE[res.verdict] : null;
  const principalShare = res && res.total_paid > 0 ? res.inputs.loan_amount / res.total_paid : 0;

  return (
    <div className="space-y-6">
      <Card title="Education loan affordability & stress test" subtitle="Enter the loan terms and your expected take-home pay after graduation.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <MoneyField label="Loan amount" value={loan} onChange={setLoan} />
          <NumField label="Interest rate a year" value={rate} onChange={setRate} min={0} max={0.3} step="0.1" scale={100} suffix="%" />
          <NumField label="Years of study" value={study} onChange={setStudy} min={1} max={6} step="1" suffix="years" hint="Disbursed in equal parts each year." />
          <NumField
            label="Moratorium after course"
            value={morat}
            onChange={setMorat}
            min={0}
            max={24}
            step="1"
            suffix="months"
            help={
              <HelpTip label="moratorium">
                Most lenders give a grace period (6–12 months) after graduation to find a job. Simple interest continues accruing during this time.
              </HelpTip>
            }
          />
          <NumField label="Years to repay" value={repay} onChange={setRepay} min={1} max={25} step="1" suffix="years" />
          <MoneyField
            label="Yearly take-home pay at start"
            value={salary}
            onChange={setSalary}
            hint={Number.isFinite(salary) && salary > 0 ? `${inr(salary / 12)} a month` : undefined}
          />
          <NumField label="Yearly pay rise" value={growth} onChange={setGrowth} min={-0.1} max={0.3} step="0.5" scale={100} suffix="%" />
          <MoneyField label="Extra paid each month (optional)" value={extra} onChange={setExtra} hint="Prepaying above EMI shortens the loan." />
          <NumField
            label="Bank processing fee (optional)"
            value={procFee}
            onChange={setProcFee}
            min={0}
            max={0.05}
            step="0.1"
            scale={100}
            suffix="% of loan"
            hint="Many lenders charge 0% to 1%. It is paid up front, on top of interest."
          />
          <NumField
            label="Tax slab for education-loan interest deduction (optional)"
            value={taxRate}
            onChange={setTaxRate}
            min={0}
            max={0.5}
            step="1"
            scale={100}
            suffix="%"
            help={
              <HelpTip label="Section 129 (formerly 80E)">
                Interest on an education loan is deductible for up to 8 years under the old tax regime (Section 129 of the Income-tax Act 2025; it was Section 80E before April 2026). Enter 20 or 30 to estimate tax savings.
              </HelpTip>
            }
          />
        </div>
        <label className="mt-4 flex items-start gap-2.5 rounded-xl bg-slate-50 p-3.5 text-sm text-slate-800">
          <input
            type="checkbox"
            checked={payDuring}
            onChange={(e) => setPayDuring(e.target.checked)}
            className="mt-0.5 size-4 rounded accent-blue-600"
          />
          <span>
            <span className="font-medium">Pay interest monthly while studying</span>{" "}
            <span className="text-slate-500">(avoids interest capitalising onto your principal before repayment starts)</span>
          </span>
        </label>
        {error && (
          <div className="mt-4">
            <Notice kind="error">{error}</Notice>
          </div>
        )}
        <div className="mt-5">
          <Button variant="primary" onClick={run} disabled={busy}>
            {busy ? "Calculating…" : "Check affordability"}
          </Button>
        </div>
      </Card>

      {res && v && (
        <div ref={resultsRef} className="scroll-mt-20 space-y-5 animate-fade-up">
          <div className={`rounded-2xl border p-5 ${v.box}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-xl font-bold text-slate-900">{v.head}</h2>
                <Chip tone={v.chip}>{pct(res.first_year_burden)} of starting pay</Chip>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="secondary"
                  className="!px-3 !py-1.5 !text-xs"
                  onClick={() => {
                    stageHandoff({
                      kind: "add_loan",
                      source: "Education Loan Check",
                      summary: `Added Education loan EMI (${inr(res.emi)}/mo for ${res.inputs.repay_years} yrs)`,
                      loan: {
                        name: "Education loan",
                        monthly_emi: Math.round(res.emi),
                        years_left: res.inputs.repay_years,
                      },
                    });
                    router.push("/plan?handoff=1");
                  }}
                >
                  Add EMI to Full Plan →
                </Button>
                <Link
                  href="/tools?tool=tax"
                  className="inline-flex items-center rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50"
                >
                  Compare 80E Tax Regime →
                </Link>
              </div>
            </div>
            <p className="mt-2 text-sm text-slate-800">
              Your monthly EMI is <strong>{inr(res.emi)}</strong> ({pct(res.first_year_burden)} of first-year pay). {v.text}
            </p>
            <p className="mt-1.5 text-sm text-slate-800">
              {res.survives_stress
                ? "It stays below 40% even in the downside stress scenarios (lower starting pay, +2% rate, or both)."
                : "In at least one stress scenario below it exceeds 40% of pay — plan a buffer before committing."}
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Monthly EMI" value={inr(res.emi)} hint={`for ${res.inputs.repay_years} years`} tone="blue" />
            <Stat
              label="Balance at repayment"
              value={inr(res.balance_at_repayment_start)}
              hint={
                res.interest_before_repayment > 0 && res.interest_paid_during_study === 0
                  ? `includes ${inr(res.interest_before_repayment)} accrued interest`
                  : "no capitalised interest"
              }
            />
            <Stat
              label={res.processing_fee > 0 ? "Interest plus fee" : "Total interest cost"}
              value={inr(res.total_cost)}
              hint={`${pct(res.cost_of_borrowing_pct)} on top of principal`}
              tone="amber"
            />
            <Stat label="Total paid back" value={inr(res.total_paid)} hint={`${pct(principalShare)} principal · ${pct(1 - principalShare)} interest`} />
          </div>

          <Card title="Stress test: what if things go worse?" subtitle="Floating rates can rise and first-job pay can land below expectations.">
            <Table caption="Loan under different conditions">
              <thead>
                <tr>
                  <Th>Scenario</Th>
                  <Th align="right">Monthly EMI</Th>
                  <Th align="right">Share of pay</Th>
                  <Th align="right">Total interest</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {res.scenarios.map((s) => (
                  <tr key={s.name} className="hover:bg-slate-50/70">
                    <Td strong>{s.name}</Td>
                    <Td align="right">{inr(s.emi)}</Td>
                    <Td align="right">
                      <Chip tone={TONE[s.tone].chip}>{pct(s.first_year_burden)}</Chip>
                    </Td>
                    <Td align="right">{inr(s.total_interest)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <p className="mt-2.5 text-xs text-slate-500">Rules of thumb: ≤25% comfortable (green), 25–40% stretched (amber), &gt;40% heavy (red).</p>
          </Card>

          <Card
            title="What would make it fit?"
            subtitle={
              res.verdict === "comfortable"
                ? "It already fits. These show how much room you have."
                : "Four things you can change, with what each one does to the EMI and the cost."
            }
          >
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Stat
                label="Borrow up to"
                value={inr(res.levers.max_loan_comfortable)}
                hint={`for a comfortable (25%) EMI; ${inr(res.levers.max_loan_ceiling)} hits the 40% ceiling`}
                tone={res.inputs.loan_amount <= res.levers.max_loan_comfortable ? "green" : "amber"}
              />
              <Stat
                label="Or earn at least"
                value={`${inr(res.levers.salary_needed_comfortable)} a year`}
                hint={`for 25%; ${inr(res.levers.salary_needed_ceiling)} for the 40% ceiling`}
                tone={res.inputs.starting_salary >= res.levers.salary_needed_comfortable ? "green" : "amber"}
              />
              <Stat
                label="Or repay over"
                value={res.levers.shortest_repay_comfortable ? `${res.levers.shortest_repay_comfortable} years` : "No term fits"}
                hint={
                  res.levers.shortest_repay_comfortable
                    ? "the shortest term that keeps the EMI comfortable"
                    : res.levers.shortest_repay_ceiling
                      ? `no term up to 25 years is comfortable; ${res.levers.shortest_repay_ceiling} years gets under 40%`
                      : "no term up to 25 years gets under 40% at this pay"
                }
              />
              <Stat
                label={res.levers.interest_choice.pay_during_study ? "Or pay interest while studying" : "Or let interest build up"}
                value={`EMI ${inr(res.levers.interest_choice.emi)}`}
                hint={
                  res.levers.interest_choice.pay_during_study
                    ? `needs ${inr(res.levers.interest_choice.cash_needed_before_repayment)} before repayment; total interest ${inr(res.levers.interest_choice.total_interest)}`
                    : `saves ${inr(res.levers.interest_choice.cash_needed_before_repayment)} of cash now; total interest ${inr(res.levers.interest_choice.total_interest)}`
                }
              />
            </div>
            <Table caption="Repayment term against EMI and cost">
              <thead>
                <tr>
                  <Th>Repay over</Th>
                  <Th align="right">Monthly EMI</Th>
                  <Th align="right">Share of pay</Th>
                  <Th align="right">Total interest</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {res.levers.tenures.map((t) => (
                  <tr key={t.years} className={t.current ? "bg-blue-50/70" : "hover:bg-slate-50/70"}>
                    <Td strong>
                      {t.years} years{t.current ? " (yours)" : ""}
                    </Td>
                    <Td align="right">{inr(t.emi)}</Td>
                    <Td align="right">
                      <Chip tone={TONE[t.tone].chip}>{pct(t.first_year_burden)}</Chip>
                    </Td>
                    <Td align="right">{inr(t.total_interest)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <p className="mt-2.5 text-xs text-slate-500">A longer term lowers the EMI but raises the total interest. Pick the shortest term you can carry.</p>
          </Card>

          <Card title="How the EMI burden eases over time" subtitle="Fixed EMI vs. growing salary (red dotted line marks 40% ceiling).">
            <Plot
              height={280}
              label="EMI as a share of pay, by year of repayment"
              data={[
                {
                  x: res.burden_by_year.map((b) => `Year ${b.year}`),
                  y: res.burden_by_year.map((b) => b.burden),
                  type: "bar",
                  marker: {
                    color: res.burden_by_year.map((b) => ({ comfortable: "#10b981", stretched: "#f59e0b", heavy: "#ef4444" })[b.tone]),
                  },
                  hovertemplate: "%{x}: %{y:.0%} of pay<extra></extra>",
                },
              ]}
              layout={{
                margin: { l: 56, r: 16, t: 16, b: 48 },
                yaxis: { tickformat: ".0%", rangemode: "tozero" },
                shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0.4, y1: 0.4, line: { color: "#dc2626", dash: "dot", width: 1.5 } }],
              }}
            />
          </Card>

          {(res.prepayment || res.tax_saving_80e) && (
            <div className="grid gap-4 sm:grid-cols-2">
              {res.prepayment && (
                <Card title="Impact of extra monthly payments">
                  <p className="text-sm text-slate-800">
                    Adding <strong>{inr(res.prepayment.extra_monthly)}/mo</strong> clears the loan in{" "}
                    <strong>
                      {Math.floor(res.prepayment.months_to_clear / 12)}y {res.prepayment.months_to_clear % 12}m
                    </strong>{" "}
                    (<strong>{res.prepayment.months_saved} months saved</strong>) and saves{" "}
                    <strong>{inr(res.prepayment.interest_saved)}</strong> in interest.
                  </p>
                </Card>
              )}
              {res.tax_saving_80e && (
                <Card title="Estimated tax saving on loan interest (Section 129, formerly 80E)">
                  <p className="text-sm text-slate-800">
                    Over the first 8 repayment years you pay ~<strong>{inr(res.tax_saving_80e.interest_in_first_8_years)}</strong> in interest, saving roughly{" "}
                    <strong>{inr(res.tax_saving_80e.estimated_saving)}</strong> at a {pct(res.tax_saving_80e.rate)} slab.
                  </p>
                  <p className="mt-1.5 text-xs text-slate-500">{res.tax_saving_80e.note}</p>
                </Card>
              )}
            </div>
          )}

          <AdviserCard
            summary={[
              `Education loan of ${inr(res.inputs.loan_amount)} at ${pct(res.inputs.rate, 1)} a year, repaid over ${res.inputs.repay_years} years: EMI ${inr(res.emi)} a month.`,
              `First-year EMI is ${pct(res.first_year_burden)} of take-home pay (rated ${res.verdict}); total interest ${inr(res.total_interest)}${res.processing_fee > 0 ? ` plus a processing fee of ${inr(res.processing_fee)}` : ""}.`,
              res.survives_stress ? "It stays below 40% of pay in the stress cases." : "It goes above 40% of pay in at least one stress case.",
            ]}
          />

          <FeedbackPrompt page="loan" />

          <Card title="Assumptions & caveats">
            <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
              <li>Equal annual disbursements at the start of each study year; monthly simple interest accrued before repayment starts.</li>
              <li>Repayment begins after study years + moratorium as a fixed EMI alongside starting salary.</li>
              <li>This checks cashflow affordability, not course ROI.</li>
            </ul>
            <p className="mt-3 text-xs text-slate-500">{res.disclaimer}</p>
          </Card>
        </div>
      )}
    </div>
  );
}
