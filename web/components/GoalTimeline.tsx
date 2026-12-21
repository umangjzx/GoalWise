"use client";

import { dueYear, TYPE_LABEL, whenText } from "@/lib/goals";
import type { GoalIn } from "@/lib/types";

const COLOR = { FIXED: "#2563eb", FLEXIBLE: "#7c3aed", RANDOM: "#d97706", RETIREMENT: "#059669" } as const;

/** One row per goal on a shared "years from now" axis; optionally clickable to open a goal in the editor. */
export default function GoalTimeline({
  goals,
  age,
  onSelect,
  selectedIndex,
}: {
  goals: GoalIn[];
  age: number;
  onSelect?: (index: number) => void;
  selectedIndex?: number | null;
}) {
  const horizon = Math.max(
    5,
    ...goals.map((g) => (dueYear(g, age) ?? 0) + (g.type === "FLEXIBLE" ? g.max_postpone ?? 0 : 0)),
  );
  const pos = (y: number) => `${Math.min(100, Math.max(0, (y / horizon) * 100))}%`;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * horizon));
  const summary = goals.map((g) => `${g.name}: ${TYPE_LABEL[g.type]}, ${whenText(g, age)}`).join("; ");

  return (
    <figure aria-label="Goal timeline" className="text-xs">
      <figcaption className="sr-only">{summary}</figcaption>
      <div className="space-y-1.5" aria-hidden>
        {goals.map((g, i) => {
          const y = dueYear(g, age);
          const isSelected = selectedIndex === i;
          const rowCls = `grid grid-cols-[6.75rem_1fr] items-center gap-2 rounded-md px-1 py-0.5 transition-colors ${
            onSelect ? "cursor-pointer hover:bg-slate-100/80" : ""
          } ${isSelected ? "bg-blue-50/90 ring-1 ring-blue-200" : ""}`;
          return (
            <div
              key={i}
              onClick={onSelect ? () => onSelect(i) : undefined}
              className={rowCls}
              title={`${g.name || "Untitled"} · ${whenText(g, age)}`}
            >
              <span className={`truncate ${isSelected ? "font-semibold text-blue-900" : "text-slate-700"}`}>
                {g.name || "—"}
              </span>
              <div className="relative h-4 rounded-full bg-slate-100">
                {g.type === "RANDOM" && (
                  <div className="absolute inset-y-1 left-1 right-1 rounded-full bg-amber-300/60" />
                )}
                {g.type === "FLEXIBLE" && y !== null && (g.max_postpone ?? 0) > 0 && (
                  <div
                    className="absolute inset-y-1 rounded-full bg-violet-200"
                    style={{ left: pos(y), width: `calc(${pos(y + (g.max_postpone ?? 0))} - ${pos(y)})` }}
                  />
                )}
                {y !== null && (
                  <div
                    className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white shadow-sm transition-transform"
                    style={{ left: pos(y), background: COLOR[g.type] }}
                  />
                )}
              </div>
            </div>
          );
        })}
        <div className="grid grid-cols-[6.75rem_1fr] gap-2 pt-0.5">
          <span />
          <div className="relative h-3.5 text-[10px] font-medium text-slate-400">
            {ticks.map((t, i) => (
              <span key={i} className="absolute -translate-x-1/2 tabular-nums" style={{ left: pos(t) }}>
                {t}y
              </span>
            ))}
          </div>
        </div>
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-slate-500" aria-hidden>
        <span className="inline-flex items-center gap-1"><span className="size-2 rounded-full bg-blue-600" />Fixed</span>
        <span className="inline-flex items-center gap-1"><span className="size-2 rounded-full bg-violet-600" />Flexible</span>
        <span className="inline-flex items-center gap-1"><span className="h-2 w-3 rounded-full bg-amber-400/80" />Random</span>
        <span className="inline-flex items-center gap-1"><span className="size-2 rounded-full bg-emerald-600" />Retire</span>
      </div>
    </figure>
  );
}
