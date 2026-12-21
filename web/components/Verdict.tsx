import type { ReactNode } from "react";
import { Chip } from "./ui";

const TONES = {
  green: "border-emerald-300 bg-emerald-50/80",
  blue: "border-blue-200 bg-blue-50/80",
  amber: "border-amber-300 bg-amber-50/80",
  red: "border-red-300 bg-red-50/80",
} as const;

/** The answer first: one headline, a chip, and a few plain sentences. Shared by the decision tools. */
export default function Verdict({
  tone,
  headline,
  chip,
  children,
}: {
  tone: keyof typeof TONES;
  headline: string;
  chip?: string;
  children: ReactNode;
}) {
  return (
    <div className={`rounded-2xl border p-5 ${TONES[tone]}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-xl font-bold text-slate-900">{headline}</h2>
        {chip && <Chip tone={tone === "red" ? "red" : tone === "amber" ? "amber" : tone === "green" ? "green" : "blue"}>{chip}</Chip>}
      </div>
      <div className="mt-2 space-y-1.5 text-sm text-slate-800">{children}</div>
    </div>
  );
}
