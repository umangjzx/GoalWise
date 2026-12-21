"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { pct } from "@/lib/format";
import { atRiskGoals, byBenefit, fixesFor, ON_TRACK, quickSettings, score, type Fix, type Scored } from "@/lib/fixes";
import { expectedSeconds, rangeText } from "@/lib/eta";
import { solveRequest } from "@/lib/run";
import type { PlanRequest, PlanResult } from "@/lib/types";
import { Button, Card, Chip, Notice } from "./ui";

interface Tried {
  fix: Fix;
  state: "waiting" | "running" | "done" | "error";
  /** Submitted, but every solver is busy with another plan. */
  queued?: boolean;
  scored?: Scored;
  error?: string;
}

/** Looks at the goals that are not on track and tries a few single changes on the same simulated futures, best first. */
export default function FixPlan({
  baseline,
  request,
  onApply,
}: {
  baseline: PlanResult;
  request: PlanRequest;
  onApply: (next: PlanRequest, label: string) => void;
}) {
  const risky = useMemo(() => atRiskGoals(baseline), [baseline]);
  const fixes = useMemo(() => fixesFor(request, baseline), [request, baseline]);
  const [tried, setTried] = useState<Tried[] | null>(null);
  const stop = useRef(false);
  const running = tried?.some((t) => t.state === "waiting" || t.state === "running") ?? false;
  useEffect(() => () => { stop.current = true; }, []);

  if (risky.length === 0 || fixes.length === 0) return null;
  const target = risky[0];

  async function start() {
    stop.current = false;
    setTried(fixes.map((fix) => ({ fix, state: "waiting" as const })));
    const patch = (i: number, p: Partial<Tried>) => setTried((ts) => ts && ts.map((t, j) => (j === i ? { ...t, ...p } : t)));
    // All the changes are sent at once: the server solves as many side by side as it has solvers and queues the rest.
    await Promise.all(
      fixes.map(async (fix, i) => {
        patch(i, { state: "running" });
        try {
          const out = await solveRequest(quickSettings(fix.apply(request)), {
            stopped: () => stop.current,
            onJob: (j) => patch(i, { queued: j.status === "queued" }),
          });
          if (!out) return;
          patch(i, { state: "done", scored: score(baseline, out.result), queued: false });
        } catch (e) {
          patch(i, { state: "error", error: (e as Error).message });
        }
      }),
    );
  }

  const done = (tried ?? []).filter((t) => t.state === "done" && t.scored);
  const ranked = [...done].sort((a, b) => byBenefit(a.scored!, b.scored!));
  const base = score(baseline, baseline);
  const helpful = (t: Tried) => t.scored!.onTrack > base.onTrack || t.scored!.progress > base.progress + 0.02;

  return (
    <Card
      id="fixes"
      title="Find ways to fix this"
      subtitle={`Starting with ${target.goal}, the most important goal below the ${pct(ON_TRACK, 0)} line (now ${pct(target.p_fully_funded)}). We try a few single changes on the same simulated futures and rank them.`}
      className="print:hidden"
    >
      {!tried ? (
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" onClick={() => void start()}>
            Try {fixes.length} changes
          </Button>
          <p className="text-xs text-slate-500">
            Takes about {rangeText(expectedSeconds(request.settings.branching, fixes.length, baseline.meta.workers ?? 1))}. Your inputs are not changed until you apply one.
          </p>
        </div>
      ) : (
        <div className="space-y-3" role="status" aria-live="polite">
          <ol className="space-y-2.5">
            {(running ? tried : [...ranked, ...tried.filter((t) => t.state !== "done")]).map((t, i) => {
              const s = t.scored;
              const good = s ? helpful(t) : false;
              return (
                <li key={t.fix.id} className={`rounded-xl border p-3.5 ${good && i === 0 && !running ? "border-emerald-300 bg-emerald-50/60" : "border-slate-200 bg-slate-50/50"}`}>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-slate-900">{t.fix.label}</span>
                        {s && !running && i === 0 && good && <Chip tone="green">Best</Chip>}
                        {s && !good && <Chip tone="slate">Little effect</Chip>}
                      </div>
                      <p className="mt-0.5 text-xs text-slate-600">{t.fix.detail}</p>
                    </div>
                    {s && good && (
                      <Button variant="secondary" className="!px-3 !py-1.5 !text-xs" onClick={() => onApply(t.fix.apply(request), t.fix.label)}>
                        Apply and re-solve
                      </Button>
                    )}
                  </div>
                  {t.state === "waiting" && <p className="mt-2 text-xs text-slate-500">Waiting…</p>}
                  {t.state === "running" && <p className="mt-2 text-xs font-medium text-blue-700">{t.queued ? "Waiting for a free solver…" : "Solving…"}</p>}
                  {t.state === "error" && <p className="mt-2 text-xs text-red-700">{t.error}</p>}
                  {s && (
                    <>
                      <p className="mt-2 text-sm text-slate-800">
                        Goals on track: <strong>{base.onTrack}</strong> → <strong>{s.onTrack}</strong> of {baseline.goals.length}
                      </p>
                      {s.moves.length > 0 && (
                        <ul className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-700">
                          {s.moves.map((m) => (
                            <li key={m.goal}>
                              {m.goal}: {pct(m.before, 0)} →{" "}
                              <span className={`font-semibold ${m.after >= m.before ? "text-emerald-700" : "text-red-700"}`}>{pct(m.after, 0)}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                      {s.worse.length > 0 && (
                        <p className="mt-1.5 text-xs text-amber-800">It pays for this by lowering {s.worse.map((w) => w.goal).join(", ")}.</p>
                      )}
                    </>
                  )}
                </li>
              );
            })}
          </ol>
          {running ? (
            <Button
              variant="ghost"
              onClick={() => {
                stop.current = true;
                setTried(null);
              }}
            >
              Stop
            </Button>
          ) : (
            <>
              {done.length > 0 && !done.some(helpful) && (
                <Notice kind="info">None of these single changes moves {target.goal} much. A bigger change, or a combination, may be needed. The what-if lab below lets you try your own.</Notice>
              )}
              <p className="text-xs text-slate-500">
                Same simulated futures for every row, so differences are the change, not luck. Small moves of 1–2 points can be solver noise. Combine changes in the what-if lab below.
              </p>
            </>
          )}
        </div>
      )}
    </Card>
  );
}
