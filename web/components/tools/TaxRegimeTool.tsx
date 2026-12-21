"use client";

import { useMemo, useState } from "react";
import { compareTaxRegimes } from "@/lib/calculators";
import { inr, pct } from "@/lib/format";
import Plot from "../Plot";
import { Card, Chip, HelpTip, MoneyField, Stat, Table, Td, Th } from "../ui";

const LAKH = 1e5;

export default function TaxRegimeTool() {
  const [grossSalary, setGrossSalary] = useState(1_600_000);
  const [otherIncome, setOtherIncome] = useState(0);
  const [salaried, setSalaried] = useState(true);
  const [sec80c, setSec80c] = useState(150_000);
  const [sec80d, setSec80d] = useState(25_000);
  const [nps80ccd1b, setNps80ccd1b] = useState(50_000);
  const [hra, setHra] = useState(180_000);
  const [homeLoan24b, setHomeLoan24b] = useState(0);
  const [eduLoan80e, setEduLoan80e] = useState(0);

  const safe = (v: number) => (Number.isFinite(v) && v >= 0 ? v : 0);

  const res = useMemo(
    () =>
      compareTaxRegimes({
        grossSalary: safe(grossSalary),
        otherIncome: safe(otherIncome),
        salaried,
        sec80c: safe(sec80c),
        sec80d: safe(sec80d),
        nps80ccd1b: safe(nps80ccd1b),
        hra: safe(hra),
        homeLoan24b: safe(homeLoan24b),
        eduLoan80e: safe(eduLoan80e),
      }),
    [grossSalary, otherIncome, salaried, sec80c, sec80d, nps80ccd1b, hra, homeLoan24b, eduLoan80e],
  );

  const chartData = useMemo(
    () => [
      {
        type: "bar",
        name: "New Regime",
        x: ["Taxable income", "Total tax (incl. cess)"],
        y: [res.newRegime.taxableIncome / LAKH, res.newRegime.totalTax / LAKH],
        marker: { color: "#2563eb" },
        hovertemplate: "New Regime: ₹%{y:.2f} lakh<extra></extra>",
      },
      {
        type: "bar",
        name: "Old Regime",
        x: ["Taxable income", "Total tax (incl. cess)"],
        y: [res.oldRegime.taxableIncome / LAKH, res.oldRegime.totalTax / LAKH],
        marker: { color: "#7c3aed" },
        hovertemplate: "Old Regime: ₹%{y:.2f} lakh<extra></extra>",
      },
    ],
    [res],
  );

  const winnerBanner =
    res.winner === "tie"
      ? { tone: "blue" as const, title: "Both regimes cost virtually the same", box: "border-blue-200 bg-blue-50/80" }
      : res.winner === "new"
        ? {
            tone: "green" as const,
            title: `New Regime saves you ${inr(res.savings)} a year`,
            box: "border-emerald-300 bg-emerald-50/80",
          }
        : {
            tone: "violet" as const,
            title: `Old Regime saves you ${inr(res.savings)} a year`,
            box: "border-violet-300 bg-violet-50/80",
          };

  return (
    <div className="space-y-5">
      <Card
        title="India Income Tax Regime Optimizer"
        subtitle="Compare the New Tax Regime (₹75k standard deduction, ₹12L 87A rebate, FY 2026-27 figures) against Old Regime deductions including 80C, HRA, NPS, 24(b) & education-loan interest. Section numbers are from the 1961 Act; the Income-tax Act 2025 renumbered them from April 2026 (for example 80E is now Section 129)."
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <MoneyField label="Annual gross salary" value={grossSalary} onChange={setGrossSalary} />
          <MoneyField label="Other income (interest, freelance)" value={otherIncome} onChange={setOtherIncome} />
          <div className="flex items-end pb-2">
            <label className="flex items-center gap-2 text-sm font-medium text-slate-800">
              <input
                type="checkbox"
                checked={salaried}
                onChange={(e) => setSalaried(e.target.checked)}
                className="size-4 rounded accent-blue-600"
              />
              Salaried (standard deduction applies)
            </label>
          </div>
        </div>

        <div className="mt-5 border-t border-slate-100 pt-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Old Regime deductions (ignored under New Regime)
          </h3>
          <div className="mt-3 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <MoneyField
              label="Section 80C (EPF, PPF, ELSS)"
              value={sec80c}
              onChange={setSec80c}
              hint="Capped at ₹1.50 lakh"
            />
            <MoneyField label="HRA exemption" value={hra} onChange={setHra} />
            <MoneyField label="Section 80D (Health insurance)" value={sec80d} onChange={setSec80d} />
            <MoneyField label="NPS 80CCD(1B)" value={nps80ccd1b} onChange={setNps80ccd1b} hint="Capped at ₹50,000" />
            <MoneyField label="Home loan interest 24(b)" value={homeLoan24b} onChange={setHomeLoan24b} hint="Capped at ₹2.00 lakh" />
            <MoneyField
              label="Education loan interest (Section 129, formerly 80E)"
              value={eduLoan80e}
              onChange={setEduLoan80e}
              help={<HelpTip label="Section 129 (formerly 80E)">No upper limit on education loan interest deduction for up to 8 years under the Old Regime.</HelpTip>}
            />
          </div>
        </div>
      </Card>

      <div className={`rounded-2xl border p-5 ${winnerBanner.box}`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-bold text-slate-900 sm:text-xl">{winnerBanner.title}</h2>
          <Chip tone={winnerBanner.tone}>{res.winner === "new" ? "New Regime wins" : res.winner === "old" ? "Old Regime wins" : "Tie"}</Chip>
        </div>
        <p className="mt-1.5 text-sm text-slate-700">
          For the Old Regime to match or beat the New Regime at a gross income of <strong>{inr(res.grossTotal)}</strong>, you need at least{" "}
          <strong>{inr(res.breakEvenDeduction)}</strong> in Chapter VI-A / HRA / 24(b) deductions (excluding standard deduction).
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="New Regime tax" value={inr(res.newRegime.totalTax)} hint={`${pct(res.newRegime.effectiveRate, 1)} effective rate`} tone="blue" />
        <Stat label="New monthly take-home" value={inr(res.newRegime.monthlyInHand)} hint="after income tax & cess" />
        <Stat label="Old Regime tax" value={inr(res.oldRegime.totalTax)} hint={`${pct(res.oldRegime.effectiveRate, 1)} effective rate`} tone="violet" />
        <Stat label="Old monthly take-home" value={inr(res.oldRegime.monthlyInHand)} hint="after income tax & cess" />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Visual comparison">
          <Plot height={270} data={chartData} label="Taxable income and total tax by regime" layout={{ barmode: "group", yaxis: { title: { text: "₹ lakh" } } }} />
        </Card>
        <Card title="Line-by-line tax breakdown">
          <Table caption="New vs Old tax regime breakdown">
            <thead>
              <tr>
                <Th>Item</Th>
                <Th align="right">New Regime</Th>
                <Th align="right">Old Regime</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              <tr>
                <Td>Gross total income</Td>
                <Td align="right">{inr(res.grossTotal)}</Td>
                <Td align="right">{inr(res.grossTotal)}</Td>
              </tr>
              <tr>
                <Td>Total deductions claimed</Td>
                <Td align="right">{inr(res.newRegime.deductionsUsed)}</Td>
                <Td align="right">{inr(res.oldRegime.deductionsUsed)}</Td>
              </tr>
              <tr>
                <Td strong>Taxable income</Td>
                <Td align="right" strong>{inr(res.newRegime.taxableIncome)}</Td>
                <Td align="right" strong>{inr(res.oldRegime.taxableIncome)}</Td>
              </tr>
              <tr>
                <Td>Slab tax before rebate</Td>
                <Td align="right">{inr(res.newRegime.slabTax)}</Td>
                <Td align="right">{inr(res.oldRegime.slabTax)}</Td>
              </tr>
              <tr>
                <Td>Section 87A rebate / marginal relief</Td>
                <Td align="right">−{inr(res.newRegime.rebate87A)}</Td>
                <Td align="right">−{inr(res.oldRegime.rebate87A)}</Td>
              </tr>
              <tr>
                <Td>4% Health &amp; Education Cess (+ surcharge)</Td>
                <Td align="right">{inr(res.newRegime.cess + res.newRegime.surcharge)}</Td>
                <Td align="right">{inr(res.oldRegime.cess + res.oldRegime.surcharge)}</Td>
              </tr>
              <tr className="bg-slate-50/90">
                <Td strong>Total tax payable</Td>
                <Td align="right" strong>{inr(res.newRegime.totalTax)}</Td>
                <Td align="right" strong>{inr(res.oldRegime.totalTax)}</Td>
              </tr>
            </tbody>
          </Table>
        </Card>
      </div>
    </div>
  );
}
