"use client";

import { useEffect, useRef, useState } from "react";
import { ASSET_LABELS, inr, pct } from "@/lib/format";
import { solveRequest } from "@/lib/run";
import type { Asset, PlanRequest, PlanResult } from "@/lib/types";
import { Button, Card, Chip, Notice, Table, Td, Th } from "./ui";

const ASSETS: Asset[] = ["equity", "debt", "gold"];
const MAX_VARIANTS = 3;

interface Change {
  id: string;
  label: string;
  apply: (r: PlanRequest) => PlanRequest;
}

function changesFor(req: PlanRequest): Change[] {
  const out: Change[] = [];
  const surplus = (k: number) => (r: PlanRequest): PlanRequest => ({
    ...r,
    household: { ...r.household, surplus: Math.round(r.household.surplus * k) },
  });
  if (req.household.surplus > 0) {
    out.push({ id: "s+", label: "Invest 20% more each year", apply: surplus(1.2) });
    out.push({ id: "s-", label: "Invest 20% less each year", apply: surplus(0.8) });
  }
  const age = req.household.age;
  req.goals.forEach((g, i) => {
    const edit = (patch: Partial<typeof g>) => (r: PlanRequest): PlanRequest => ({
      ...r,
      goals: r.goals.map((x, j) => (j === i ? { ...x, ...patch } : x)),
    });
    if (g.type === "FIXED" || g.type === "FLEXIBLE") {
      const y = g.year ?? 0;
      if (y < 40) out.push({ id: `d${i}`, label: `${g.name}: one year later`, apply: edit({ year: y + 1 }) });
      if (y > 0) out.push({ id: `e${i}`, label: `${g.name}: one year earlier`, apply: edit({ year: y - 1 }) });
    }
    if (g.type === "RETIREMENT" && g.retire_age != null) {
      const ra = g.retire_age;
      const set = (a: number) => edit({ retire_age: a, year: a - age });
      if (ra + 2 <= 90 && ra + 2 - age <= 40)
        out.push({ id: `r+${i}`, label: `${g.name}: retire 2 years later (age ${ra + 2})`, apply: set(ra + 2) });
      if (ra - 2 > age && ra - 2 >= 40)
        out.push({ id: `r-${i}`, label: `${g.name}: retire 2 years earlier (age ${ra - 2})`, apply: set(ra - 2) });
    }
  });
  return out;
}

interface Variant {
  id: string;
  label: string;
  state: "running" | "done" | "error";
  result?: PlanResult;
  error?: string;
}

function delta(a: number, b: number) {
  const d = (b - a) * 100;
  if (!Number.isFinite(d) || Math.abs(d) < 0.5) return <span className="text-slate-400">no change</span>;
  const up = d > 0;
  return (
    <span className={`font-semibold ${up ? "text-emerald-700" : "text-red-700"}`}>
      {up ? "▲ +" : "▼ −"}
      {Math.abs(d).toFixed(0)} pts
    </span>
  );
}

export default function WhatIf({ baseline, request }: { baseline: PlanResult; request: PlanRequest }) {
  const changes = changesFor(request);
  const [pick, setPick] = useState(changes[0]?.id ?? "");
  const [variants, setVariants] = useState<Variant[]>([]);
  const stop = useRef(false);
  useEffect(() => () => { stop.current = true; }, []);
  const busy = variants.some((v) => v.state === "running");

  const runChange = async (ch: Change) => {
    if (busy || variants.length >= MAX_VARIANTS) return;
    stop.current = false;
    const key = `${ch.id}-${variants.length}`;
    setVariants((v) => [...v, { id: key, label: ch.label, state: "running" }]);
    const patch = (p: Partial<Variant>) => setVariants((vs) => vs.map((v) => (v.id === key ? { ...v, ...p } : v)));
    try {
      const out = await solveRequest(ch.apply(request), { stopped: () => stop.current });
      if (out) patch({ state: "done", result: out.result });
    } catch (e) {
      patch({ state: "error", error: (e as Error).message });
    }
  };

  const run = async () => {
    const ch = changes.find((c) => c.id === pick);
    if (ch) await runChange(ch);
  };

  const done = variants.filter((v) => v.state === "done" && v.result) as (Variant & { result: PlanResult })[];
  const goalNames = baseline.goals.map((g) => g.goal);
  const p = (r: PlanResult, name: string) => r.goals.find((g) => g.goal === name)?.p_fully_funded ?? NaN;

  return (
    <Card
      id="whatif"
      title="What-if scenario lab"
      subtitle="Test up to three single-change counterfactuals on the exact same simulated futures."
    >
      {changes.length === 0 ? (
        <p className="text-sm text-slate-600">There is nothing to vary in this plan.</p>
      ) : (
        <div className="space-y-3 print:hidden">
          <div className="flex flex-wrap gap-1.5">
            {changes.slice(0, 4).map((c) => (
              <button
                key={c.id}
                type="button"
                disabled={busy || variants.length >= MAX_VARIANTS}
                onClick={() => {
                  setPick(c.id);
                  void runChange(c);
                }}
                className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700 transition hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800 disabled:opacity-50"
              >
                + {c.label}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-60 flex-1">
              <label htmlFor="whatif-pick" className="block text-xs font-semibold uppercase tracking-wider text-slate-500">
                Or pick any change
              </label>
              <select
                id="whatif-pick"
                value={pick}
                onChange={(e) => setPick(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm shadow-xs focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/15"
              >
                {changes.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
            <Button variant="primary" onClick={run} disabled={busy || variants.length >= MAX_VARIANTS}>
              {busy ? "Solving…" : "Compare"}
            </Button>
            {variants.length > 0 && !busy && (
              <Button variant="ghost" onClick={() => setVariants([])}>
                Clear
              </Button>
            )}
          </div>
        </div>
      )}

      {variants.length >= MAX_VARIANTS && !busy && (
        <p className="mt-2 text-xs text-slate-500">Maximum of 3 comparisons reached. Clear them to test more.</p>
      )}
      <div role="status" aria-live="polite" className="mt-2 space-y-2 text-sm text-slate-700">
        {variants
          .filter((v) => v.state === "running")
          .map((v) => (
            <p key={v.id} className="rounded-lg bg-blue-50 px-3 py-2 text-blue-900">
              Solving “{v.label}”…
            </p>
          ))}
        {variants
          .filter((v) => v.state === "error")
          .map((v) => (
            <Notice key={v.id} kind="error" title={`“${v.label}” could not be solved`}>
              {v.error}
            </Notice>
          ))}
      </div>

      {done.length > 0 && (
        <div className="mt-4">
          <Table caption="Your plan compared with each change">
            <thead>
              <tr>
                <Th>&nbsp;</Th>
                <Th align="right">Your plan</Th>
                {done.map((v) => (
                  <Th key={v.id} align="right">
                    {v.label}
                  </Th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              <tr>
                <Td strong>Invest this year</Td>
                <Td align="right">{inr(baseline.first_stage.invest_now)}</Td>
                {done.map((v) => (
                  <Td key={v.id} align="right">
                    {inr(v.result.first_stage.invest_now)}
                  </Td>
                ))}
              </tr>
              {ASSETS.map((a) => (
                <tr key={a}>
                  <Td>{ASSET_LABELS[a]} share</Td>
                  <Td align="right">{pct(baseline.first_stage.asset_split[a])}</Td>
                  {done.map((v) => (
                    <Td key={v.id} align="right">
                      {pct(v.result.first_stage.asset_split[a])}
                    </Td>
                  ))}
                </tr>
              ))}
              <tr className="bg-slate-50/70">
                <Td strong>Goal funding probability</Td>
                <Td align="right">&nbsp;</Td>
                {done.map((v) => (
                  <Td key={v.id} align="right">
                    &nbsp;
                  </Td>
                ))}
              </tr>
              {goalNames.map((name) => (
                <tr key={name} className="hover:bg-slate-50/70">
                  <Td>{name}</Td>
                  <Td align="right">{pct(p(baseline, name))}</Td>
                  {done.map((v) => (
                    <Td key={v.id} align="right">
                      <div className="font-semibold">{pct(p(v.result, name))}</div>
                      <div className="text-xs">{delta(p(baseline, name), p(v.result, name))}</div>
                    </Td>
                  ))}
                </tr>
              ))}
            </tbody>
          </Table>
          <div className="mt-2.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <Chip tone="slate">Identical futures</Chip>
            Small differences of 1–2 points can reflect solver MIP gap or tree discreteness.
          </div>
        </div>
      )}
    </Card>
  );
}
