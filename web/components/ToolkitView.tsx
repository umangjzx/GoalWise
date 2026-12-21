"use client";

import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { CalculatorIcon, FlameIcon, LandmarkIcon, ScaleIcon, TrendingUpIcon } from "./Icons";
import FireTool from "./tools/FireTool";
import InflationTool from "./tools/InflationTool";
import LoanPrepayTool from "./tools/LoanPrepayTool";
import SipStepUpTool from "./tools/SipStepUpTool";
import TaxRegimeTool from "./tools/TaxRegimeTool";

const TOOLS = [
  {
    id: "sip",
    label: "SIP & Reverse Goal",
    blurb: "Step-up SIPs, real buying power & target solver",
    icon: TrendingUpIcon,
  },
  {
    id: "tax",
    label: "Tax Regime Optimizer",
    blurb: "New vs Old Regime (80C, HRA, 80D, 80E)",
    icon: LandmarkIcon,
  },
  {
    id: "prepay",
    label: "Prepay vs Invest",
    blurb: "Slash loan interest or invest the surplus?",
    icon: ScaleIcon,
  },
  {
    id: "fire",
    label: "FIRE Stress-Tester",
    blurb: "India SWR, Coast-FIRE & age 90 trajectory",
    icon: FlameIcon,
  },
  {
    id: "inflation",
    label: "Goal Inflation Lab",
    blurb: "Education, health & idle cash reality check",
    icon: CalculatorIcon,
  },
] as const;

type ToolId = (typeof TOOLS)[number]["id"];
const VALID_TOOLS = new Set<string>(TOOLS.map((t) => t.id));

const subscribeUrl = (cb: () => void) => {
  window.addEventListener("popstate", cb);
  return () => window.removeEventListener("popstate", cb);
};
const getToolFromUrl = (): ToolId | null => {
  const q = new URLSearchParams(window.location.search).get("tool");
  return q && VALID_TOOLS.has(q) ? (q as ToolId) : null;
};

export default function ToolkitView() {
  const urlTool = useSyncExternalStore(subscribeUrl, getToolFromUrl, () => null);
  const [picked, setPicked] = useState<ToolId | null>(null);
  const tab = picked ?? urlTool ?? "sip";

  const selectTab = (id: ToolId) => {
    setPicked(id);
    const url = new URL(window.location.href);
    url.searchParams.set("tool", id);
    window.history.replaceState(null, "", url.pathname + url.search);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700 ring-1 ring-blue-200/80">
            Instant Client-Side Calculators
          </span>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
            Indian Household Financial Toolkit
          </h1>
          <p className="mt-1 max-w-3xl text-sm text-slate-600 sm:text-base">
            Interactive, zero-latency calculators built for Indian tax rules, step-up SIPs, loan prepayments, and goal inflation.
            When you&apos;re ready to combine multiple goals under uncertainty, send any result straight into the{" "}
            <Link href="/plan" className="font-semibold text-blue-700 underline underline-offset-2">
              Full Stochastic Planner
            </Link>
            .
          </p>
        </div>
      </div>

      <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-5" role="tablist" aria-label="Financial tools">
        {TOOLS.map((t) => {
          const active = tab === t.id;
          const Icon = t.icon;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => selectTab(t.id)}
              className={`flex items-start gap-3 rounded-2xl border p-3.5 text-left transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                active
                  ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                  : "border-slate-200/90 bg-white text-slate-800 hover:border-slate-300 hover:bg-slate-50"
              }`}
            >
              <div
                className={`mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg ${
                  active ? "bg-white/15 text-blue-300" : "bg-blue-50 text-blue-700"
                }`}
              >
                <Icon className="size-4" />
              </div>
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold">{t.label}</div>
                <div className={`mt-0.5 text-xs leading-snug ${active ? "text-slate-300" : "text-slate-500"}`}>
                  {t.blurb}
                </div>
              </div>
            </button>
          );
        })}
      </div>

      <div key={tab} className="animate-fade-up">
        {tab === "sip" && <SipStepUpTool />}
        {tab === "tax" && <TaxRegimeTool />}
        {tab === "prepay" && <LoanPrepayTool />}
        {tab === "fire" && <FireTool />}
        {tab === "inflation" && <InflationTool />}
      </div>
    </div>
  );
}
