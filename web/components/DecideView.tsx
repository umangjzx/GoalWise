"use client";

import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import EduLoanCheck from "./EduLoanCheck";
import WhichTool from "./WhichTool";
import { CalculatorIcon, LandmarkIcon, ScaleIcon, SlidersIcon, TrendingUpIcon } from "./Icons";
import LumpVsSip from "./LumpVsSip";
import PrepayVsInvest from "./PrepayVsInvest";

const TABS = [
  { id: "loan", label: "Education loan", blurb: "Affordability, moratorium interest, 80E & stress test", icon: LandmarkIcon },
  { id: "prepay", label: "Prepay vs invest", blurb: "Spare money: pay down a loan or invest it?", icon: SlidersIcon },
  { id: "lump", label: "Lump sum vs SIP", blurb: "Invest all at once or stagger over 3–24 months?", icon: TrendingUpIcon },
] as const;

type TabId = (typeof TABS)[number]["id"];

const subscribeUrl = (cb: () => void) => {
  window.addEventListener("popstate", cb);
  return () => window.removeEventListener("popstate", cb);
};
const getTabFromUrl = (): TabId | null => {
  const q = new URLSearchParams(window.location.search).get("tab");
  return q === "loan" || q === "prepay" || q === "lump" ? q : null;
};

export default function DecideView() {
  const urlTab = useSyncExternalStore(subscribeUrl, getTabFromUrl, () => null);
  const [picked, setPicked] = useState<TabId | null>(null);
  const tab = picked ?? urlTab ?? "loan";

  const selectTab = (id: TabId) => {
    setPicked(id);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", id);
    window.history.replaceState(null, "", url.pathname + url.search);
  };
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700 ring-1 ring-blue-200/80">
            <ScaleIcon className="size-3.5" />
            Trade-Off Decision Lab
          </span>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
            Decisions students &amp; young earners face
          </h1>
          <p className="mt-1 max-w-3xl text-sm text-slate-600 sm:text-base">
            Each tool gives you the answer first, then the odds, the downside and what you can change, from stress tests and 4,000 simulated market futures.
          </p>
        </div>
        <Link
          href="/tools"
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-2xs hover:bg-slate-50"
        >
          <CalculatorIcon className="size-4 text-blue-600" />
          More calculators in Toolkit →
        </Link>
      </div>

      <WhichTool where="decide" />

      <div className="grid gap-3 sm:grid-cols-3" role="tablist" aria-label="Decision">
        {TABS.map((t) => {
          const active = tab === t.id;
          const Icon = t.icon;
          return (
            <button
              key={t.id}
              role="tab"
              aria-selected={active}
              type="button"
              onClick={() => selectTab(t.id)}
              className={`flex items-start gap-3 rounded-2xl border p-4 text-left transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                active
                  ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                  : "border-slate-200/90 bg-white text-slate-800 hover:border-slate-300 hover:bg-slate-50"
              }`}
            >
              <div
                className={`mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-xl ${
                  active ? "bg-white/15 text-blue-300" : "bg-blue-50 text-blue-700"
                }`}
              >
                <Icon className="size-4.5" />
              </div>
              <div>
                <span className="block text-sm font-semibold sm:text-base">{t.label}</span>
                <span className={`mt-0.5 block text-xs ${active ? "text-slate-300" : "text-slate-500"}`}>{t.blurb}</span>
              </div>
            </button>
          );
        })}
      </div>

      <div key={tab} className="animate-fade-up">
        {tab === "loan" ? <EduLoanCheck /> : tab === "prepay" ? <PrepayVsInvest /> : <LumpVsSip />}
      </div>
    </div>
  );
}
