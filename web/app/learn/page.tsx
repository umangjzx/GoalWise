import Link from "next/link";
import type { ReactNode } from "react";
import AdviserCard from "@/components/AdviserCard";
import ReadyChecklist from "@/components/ReadyChecklist";
import { BookOpenIcon } from "@/components/Icons";
import { RATES, ratePct } from "@/lib/rates";

export const metadata = { title: "Start investing — goalwise" };

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-2xl border border-slate-200/90 bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.03),0_4px_14px_rgba(15,23,42,0.03)]">
      <h2 className="text-lg font-bold tracking-tight text-slate-900">{title}</h2>
      <div className="mt-3 space-y-3 text-sm leading-6 text-slate-700">{children}</div>
    </section>
  );
}

const OPTIONS = [
  {
    name: "Savings account / Fixed Deposit",
    good: "Safe, simple, predictable nominal return.",
    watch: "Post-tax interest barely beats inflation, so real wealth grows slowly.",
    fit: "Emergency fund and goals within 1–3 years.",
  },
  {
    name: "Debt & Liquid Mutual Funds",
    good: "Usually steadier than equities with easy liquidity.",
    watch: "Not guaranteed; gains are taxed at your income-tax slab.",
    fit: "Goals 1–5 years away and the defensive sleeve of a long-term plan.",
  },
  {
    name: "PPF & EPF",
    good: "Government-backed, tax-advantaged long-term compounding.",
    watch: "Long lock-ins (15 years for PPF). Interest rates are reviewed periodically.",
    fit: "Long-term debt foundation & retirement.",
  },
  {
    name: "NPS (National Pension System)",
    good: "Ultra-low cost retirement vehicle with tax benefits.",
    watch: "Locked until age 60; a portion must purchase an annuity.",
    fit: "Dedicated retirement savings only.",
  },
  {
    name: "Equity & Nifty Index Funds",
    good: "Historically the strongest engine for beating inflation over 7+ years.",
    watch: "Can drop 30%+ in crashes — never put short-term money here.",
    fit: "Goals 7+ years away.",
  },
  {
    name: "Gold (Gold ETFs / Funds)",
    good: "Low correlation with equities; helps cushion portfolios in crises.",
    watch: "Produces no cashflow and can stagnate for years.",
    fit: "A measured diversifier (5–15%) in a multi-goal mix.",
  },
];

const STEPS = [
  "Build your safety net first: 3–6 months emergency cash, zero high-interest debt, and health insurance.",
  "List every goal with its today's-price target and deadline — this is the exact input for Goalwise.",
  "Match time horizon to risk: near-term needs go to safe debt, distant goals can hold equity.",
  "Complete KYC once (PAN, Aadhaar, bank account) via a SEBI-registered platform or AMC website.",
  "Prefer low-cost Direct plans over Regular plans (a 1% annual fee gap compounds massively over 20 years).",
  "Automate a monthly SIP and step it up as your income rises.",
  "Rebalance once a year; ignore daily market noise and don't panic-sell during drawdowns.",
];

const LINKS = [
  { href: "https://investor.sebi.gov.in", label: "SEBI Investor Portal: education & grievance redressal" },
  { href: "https://www.sebi.gov.in", label: "SEBI: verify registered advisers and intermediaries" },
  { href: "https://www.amfiindia.com", label: "AMFI: mutual fund disclosures, NAVs & factsheets" },
  { href: "https://www.rbi.org.in", label: "RBI: banking rules & repo/rate updates" },
  { href: "https://www.epfindia.gov.in", label: "EPFO: Employee Provident Fund portal" },
  { href: "https://www.npstrust.org.in", label: "NPS Trust: National Pension System rules" },
  { href: "https://www.indiapost.gov.in", label: "India Post: PPF & small-savings schemes" },
];

const GLOSSARY: [string, string][] = [
  ["SIP", "Systematic Investment Plan: investing a fixed amount every month automatically."],
  ["NAV", "Net Asset Value: the per-unit market price of a mutual fund."],
  ["Index fund", "A passive fund tracking an index like the Nifty 50 at minimal expense ratio."],
  ["Expense ratio", "Annual fund management fee deducted from your NAV (Direct < Regular)."],
  ["XIRR", "Exact annualised return accounting for the date of every SIP deposit and withdrawal."],
  ["Inflation", "Annual rise in prices that erodes what ₹1 lakh can buy in the future."],
  ["CVaR (Tail risk)", "Average shortfall across the worst 10% of simulated scenarios."],
  ["Drawdown", "Peak-to-trough percentage drop during a market decline."],
];

export default function Learn() {
  return (
    <div className="mx-auto space-y-6">
      <div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700 ring-1 ring-blue-200/80">
          <BookOpenIcon className="size-3.5" />
          Financial Literacy &amp; Onboarding
        </span>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">New to investing? Start here</h1>
        <p className="mt-1 text-sm text-slate-600 sm:text-base">
          Plain-language foundations for Indian households and students — education only, never product advice.
        </p>
      </div>

      <ReadyChecklist />

      <div className="grid items-start gap-6 lg:grid-cols-2">
      <Section title="Seven steps to start cleanly">
        <ol className="list-decimal space-y-2 pl-5">
          {STEPS.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
        <div className="mt-4 flex flex-wrap gap-2 pt-2">
          <Link href="/quick" className="rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700">
            Try Quick Check →
          </Link>
          <Link href="/tools" className="rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50">
            Open Financial Toolkit →
          </Link>
          <Link href="/plan" className="rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50">
            Build a Full Multi-Goal Plan →
          </Link>
        </div>
      </Section>

      <Section title="Tax & rate reference notes (checked December 2026)">
        <ul className="list-disc space-y-1.5 pl-5">
          <li>
            <strong>Equity mutual funds:</strong> LTCG (&gt;12 months) taxed at {ratePct("equity_ltcg_rate")} above ₹{(RATES.equity_ltcg_exempt.value / 100000).toFixed(2)} lakh/year; STCG at 20%.
          </li>
          <li>
            <strong>Debt &amp; gold funds:</strong> Generally taxed at income-tax slab rates; verify current Finance Act rules.
          </li>
          <li>
            <strong>PPF:</strong> {ratePct("ppf_rate")} for {RATES.ppf_rate.period.split(" (")[0]} (reviewed every quarter by the Ministry of Finance).
          </li>
          <li>
            <strong>Education-loan interest:</strong> deductible for up to {RATES.education_loan_interest_years.value} years under the old tax regime. This is Section 129 of the Income-tax Act 2025 (it was Section 80E until 31 March 2026).
          </li>
        </ul>
      </Section>
      </div>

      <Section title="The main asset options in India">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {OPTIONS.map((o) => (
            <div key={o.name} className="rounded-xl border border-slate-200/90 bg-slate-50/50 p-4">
              <h3 className="font-bold text-slate-900">{o.name}</h3>
              <p className="mt-1.5 text-xs">
                <span className="font-semibold text-emerald-700">Strength:</span> {o.good}
              </p>
              <p className="mt-1 text-xs">
                <span className="font-semibold text-amber-800">Watch out:</span> {o.watch}
              </p>
              <p className="mt-1 text-xs">
                <span className="font-semibold text-slate-900">Best fit:</span> {o.fit}
              </p>
            </div>
          ))}
        </div>
      </Section>

      <div className="grid gap-5 md:grid-cols-2">
        <Section title="Common beginner mistakes">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>Putting money needed in 1–3 years into equities.</li>
            <li>Chasing last year&apos;s top-performing fund.</li>
            <li>Panic-selling during market drawdowns.</li>
            <li>Investing without clear goal dates or priorities.</li>
            <li>Overpaying 1%+ yearly commissions on Regular plans.</li>
          </ul>
        </Section>

        <Section title="Official portals">
          <ul className="space-y-1.5">
            {LINKS.map((l) => (
              <li key={l.href}>
                <a href={l.href} target="_blank" rel="noopener noreferrer" className="font-medium text-blue-700 underline underline-offset-2 hover:text-blue-900">
                  {l.label}
                </a>
              </li>
            ))}
          </ul>
        </Section>
      </div>

      <AdviserCard title="When you want real advice" />

      <Section title="Key glossary">
        <dl className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {GLOSSARY.map(([k, v]) => (
            <div key={k} className="rounded-xl border border-slate-200/70 bg-slate-50/70 p-3">
              <dt className="font-bold text-slate-900">{k}</dt>
              <dd className="mt-0.5 text-xs text-slate-600">{v}</dd>
            </div>
          ))}
        </dl>
      </Section>
    </div>
  );
}
