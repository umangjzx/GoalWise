import type { ReactNode } from "react";
import { InfoIcon } from "@/components/Icons";
import DataStatus from "@/components/DataStatus";
import { DISCLAIMER_SHORT } from "@/lib/constants";

export const metadata = { title: "About & method — goalwise" };

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-2xl border border-slate-200/90 bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.03),0_4px_14px_rgba(15,23,42,0.03)]">
      <h2 className="text-lg font-bold tracking-tight text-slate-900">{title}</h2>
      <div className="mt-3 space-y-3 text-sm leading-6 text-slate-700">{children}</div>
    </section>
  );
}

export default function About() {
  return (
    <div className="mx-auto space-y-6">
      <div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700 ring-1 ring-blue-200/80">
          <InfoIcon className="size-3.5" />
          Methodology &amp; Academic Scope
        </span>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">About &amp; method</h1>
        <p className="mt-1 text-sm text-slate-600 sm:text-base">
          How the multistage stochastic optimiser works, what data powers it, and its known limits.
        </p>
      </div>

      <div className="rounded-2xl border border-amber-300 bg-amber-50/90 p-5 text-sm leading-6 text-amber-950">
        <strong className="font-semibold">Important disclaimer.</strong> {DISCLAIMER_SHORT} Talk to a SEBI-registered investment adviser before acting on financial decisions.
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-2">
      <div className="space-y-6">
      <Section title="Why plan goals together?">
        <p>
          Indian households rarely save for a single isolated goal. A child&apos;s education, a flexible home down payment, unexpected medical expenses, and retirement compete for the exact same pool of savings. Standard SIP calculators treat each goal in isolation. <strong>goalwise</strong> optimises them <em>jointly</em>: deciding today and across branching future scenarios how much to allocate, which assets to hold, and which lower-priority goal gives way first during market stress.
        </p>
      </Section>

      <Section title="Model architecture">
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong>Scenario tree.</strong> Equity, debt, gold, and four inflation series (general, education, health, housing) are block-bootstrapped in 12-month Indian financial-year blocks with moment matching.
          </li>
          <li>
            <strong>Four goal types.</strong> Fixed-date, Flexible (postponable at a penalty), Random (stochastic one-time shocks), and Retirement (survival-weighted corpus using the India SRS 2016–20 life table).
          </li>
          <li>
            <strong>Stochastic MILP (Pyomo + HiGHS).</strong> Optimises contributions, asset weights, inter-goal transfers, realised capital-gains tax, and CVaR tail-risk limits on protected goals.
          </li>
          <li>
            <strong>Beyond the tree.</strong> Goals maturing past the explicit branching horizon receive discounted, inflation-adjusted terminal credits; rolling annual re-optimisation updates decisions over time.
          </li>
        </ul>
      </Section>

      </div>
      <div className="space-y-6">
      <Section title="Key limits & assumptions">
        <ul className="list-disc space-y-2 pl-5">
          <li>Historical Indian gold returns (2000–2026) were unusually strong; the default <em>Blended</em> view tempers this bias toward neutral long-run expectations.</li>
          <li>Retirement uses the all-persons ORGI SRS 2020–24 life table (published May 2026) (not sex- or health-specific), paired with a Monte Carlo drawdown stress check.</li>
          <li>Capital gains tax in the optimiser uses flat average-cost bounds (12.5% equity/gold, 30% debt) without exemptions or loss set-offs.</li>
          <li>Goal-specific CPI sub-indices exist from 2013 onward; earlier years impute sub-index spreads from general CPI.</li>
        </ul>
      </Section>

      <Section title="Open data & open-source stack">
        <p>
          Powered by AMFI/MFapi.in fund NAVs, FRED &amp; Yahoo Finance market series, MoSPI eSankhyiki CPI tables, and ORGI SRS life tables. Built with Python, Pyomo, HiGHS, FastAPI, Next.js, Tailwind CSS, and Plotly.
        </p>
      </Section>
      </div>
      </div>

      <Section title="Data dates & rates">
        <DataStatus />
      </Section>
    </div>
  );
}
