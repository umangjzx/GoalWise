import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { Geist } from "next/font/google";
import Navbar from "@/components/Navbar";
import "./globals.css";

const geist = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "goalwise — multi-goal household investing planner & financial toolkit",
  description:
    "Research decision-support platform: priority-based multi-goal investment planning with multistage stochastic optimisation and Indian financial calculators.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${geist.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col text-slate-900 selection:bg-blue-100 selection:text-blue-900">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded-md focus:bg-white focus:px-3 focus:py-2 focus:text-sm focus:font-medium focus:shadow"
        >
          Skip to content
        </a>

        <div className="border-b border-amber-200/80 bg-amber-50/90 px-4 py-1.5 text-center text-xs text-amber-950 print:border-slate-300 print:bg-white">
          <span className="inline-flex flex-wrap items-center justify-center gap-x-1.5 gap-y-0.5">
            <strong className="font-semibold">Research &amp; planning tool, not financial advice.</strong>
            <span className="text-amber-800">Simulations reflect Indian historical data, not future guarantees.</span>
            <Link href="/about" className="font-semibold text-amber-900 underline decoration-amber-400 underline-offset-2 hover:text-amber-950">
              Method, data dates &amp; disclaimer
            </Link>
          </span>
        </div>

        <Navbar />

        <main id="main" className="mx-auto w-full max-w-[90rem] flex-1 px-4 py-6 sm:px-6 sm:py-8">
          {children}
        </main>

        <footer className="border-t border-slate-200/80 bg-white/90 px-4 py-6 text-xs text-slate-600 print:hidden">
          <div className="mx-auto flex max-w-[90rem] flex-col items-center justify-between gap-4 sm:flex-row sm:px-2">
            <div className="text-center sm:text-left">
              <p className="font-medium text-slate-800">
                goalwise · M.Sc. Decision &amp; Computing Sciences Research Project
              </p>
              <p className="mt-0.5 text-slate-500">
                Open data (AMFI/MFapi, FRED, MoSPI eSankhyiki, ORGI SRS) · Open-source stack (Pyomo + HiGHS, FastAPI, Next.js)
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-x-4 gap-y-1 font-medium text-slate-600">
              <Link href="/plan" className="hover:text-slate-900">Full Plan</Link>
              <Link href="/quick" className="hover:text-slate-900">Quick Check</Link>
              <Link href="/tools" className="hover:text-slate-900">Toolkit</Link>
              <Link href="/decide" className="hover:text-slate-900">Decisions</Link>
              <Link href="/backtest" className="hover:text-slate-900">Backtest</Link>
              <Link href="/learn" className="hover:text-slate-900">Learn</Link>
              <Link href="/about" className="hover:text-slate-900">About</Link>
            </div>
          </div>
        </footer>
      </body>
    </html>
  );
}
