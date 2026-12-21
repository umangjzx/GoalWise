import Link from "next/link";
import type { ReactNode } from "react";
import { InfoIcon } from "./Icons";

type Where = "sip" | "quick" | "decide" | "plan";

const L = ({ href, children }: { href: string; children: ReactNode }) => (
  <Link href={href} className="font-semibold text-blue-700 underline underline-offset-2 hover:text-blue-900">
    {children}
  </Link>
);

/** One line that says what this tool is for and where to go if the question is really a different one. */
const NOTES: Record<Where, ReactNode> = {
  sip: (
    <>
      <strong>This gives one number</strong> at a return you choose, instantly. Want the range, with bad and good years, from 4,000 simulated futures?{" "}
      <L href="/quick">Use Quick Check</L>.
    </>
  ),
  quick: (
    <>
      <strong>This shows a range</strong> from 4,000 simulated futures. Want one instant number at a return you pick?{" "}
      <L href="/tools?tool=sip">Use the SIP calculator</L>. Saving for several goals at once? <L href="/plan">Use the Full plan</L>.
    </>
  ),
  decide: (
    <>
      <strong>This compares specific either-or choices.</strong> Not sure how much to invest at all? <L href="/quick">Start with Quick Check</L>. Several goals competing for the same money?{" "}
      <L href="/plan">Use the Full plan</L>.
    </>
  ),
  plan: (
    <>
      <strong>This is for several goals sharing one budget.</strong> Only one goal, or just curious what a SIP could become? <L href="/quick">Quick Check</L> is faster. New to investing?{" "}
      <L href="/learn">Start here</L>.
    </>
  ),
};

export default function WhichTool({ where }: { where: Where }) {
  return (
    <p role="note" className="flex items-start gap-2 rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm text-slate-700">
      <InfoIcon className="mt-0.5 size-4 shrink-0 text-slate-400" />
      <span>{NOTES[where]}</span>
    </p>
  );
}
