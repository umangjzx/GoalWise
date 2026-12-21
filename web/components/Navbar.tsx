"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import {
  BookOpenIcon,
  BoltIcon,
  BrandLogo,
  CalculatorIcon,
  ChartBarIcon,
  InfoIcon,
  MenuIcon,
  ScaleIcon,
  TargetIcon,
  XIcon,
} from "./Icons";

const NAV = [
  { href: "/learn", label: "Learn", short: "Learn", icon: BookOpenIcon, desc: "New to investing? Start here" },
  { href: "/quick", label: "Quick Check", short: "Quick", icon: BoltIcon, desc: "4,000-future simulator & MF lookback" },
  { href: "/decide", label: "Decisions", short: "Decide", icon: ScaleIcon, desc: "Education loan, prepay vs invest, lump sum vs SIP" },
  { href: "/tools", label: "Toolkit", short: "Tools", icon: CalculatorIcon, desc: "SIP, Tax, Prepayment, FIRE & Inflation" },
  { href: "/plan", label: "Full Plan", short: "Plan", icon: TargetIcon, desc: "Several goals, one budget, with priorities" },
  { href: "/backtest", label: "Backtest", short: "Backtest", icon: ChartBarIcon, desc: "FY2008–2016 historical study" },
  { href: "/about", label: "About", short: "About", icon: InfoIcon, desc: "Method, model & caveats" },
] as const;

export default function Navbar() {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  const isActive = (href: string) => (href === "/" ? pathname === "/" : pathname?.startsWith(href));

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/85 backdrop-blur-md print:hidden">
      <div className="mx-auto flex max-w-[90rem] items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        <Link
          href="/"
          className="group flex items-center gap-2.5 rounded-lg py-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
        >
          <BrandLogo className="size-8 transition-transform duration-200 group-hover:scale-105" />
          <div className="leading-tight">
            <span className="flex items-center gap-1.5 text-base font-bold tracking-tight text-slate-900 sm:text-lg">
              goalwise
              <span className="hidden rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-slate-600 sm:inline">
                India
              </span>
            </span>
            <span className="hidden text-[11px] font-medium text-slate-500 lg:block">
              Wealth &amp; Decision Lab
            </span>
          </div>
        </Link>

        <nav aria-label="Main" className="hidden items-center gap-1 lg:flex">
          {NAV.map((n) => {
            const active = isActive(n.href);
            const Icon = n.icon;
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                title={n.desc}
                className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 lg:px-3 ${
                  active
                    ? "bg-slate-900 text-white shadow-sm"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className={`size-4 shrink-0 ${active ? "text-blue-300" : "text-slate-400"}`} />
                <span>{n.label}</span>
              </Link>
            );
          })}
        </nav>

        <button
          type="button"
          aria-expanded={mobileOpen}
          aria-label="Toggle navigation menu"
          onClick={() => setMobileOpen((o) => !o)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm font-medium text-slate-700 shadow-xs hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 lg:hidden"
        >
          {mobileOpen ? <XIcon className="size-4" /> : <MenuIcon className="size-4" />}
          <span>Menu</span>
        </button>
      </div>

      {mobileOpen && (
        <nav aria-label="Mobile navigation" className="border-t border-slate-200 bg-white px-4 py-3 shadow-lg lg:hidden">
          <div className="grid gap-1">
            {NAV.map((n) => {
              const active = isActive(n.href);
              const Icon = n.icon;
              return (
                <Link
                  key={n.href}
                  href={n.href}
                  onClick={() => setMobileOpen(false)}
                  aria-current={active ? "page" : undefined}
                  className={`flex items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium ${
                    active ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className={`size-4 ${active ? "text-blue-300" : "text-slate-500"}`} />
                    <span>
                      <span className="block font-semibold">{n.label}</span>
                      <span className={`block text-xs ${active ? "text-slate-300" : "text-slate-500"}`}>{n.desc}</span>
                    </span>
                  </span>
                </Link>
              );
            })}
          </div>
        </nav>
      )}
    </header>
  );
}
