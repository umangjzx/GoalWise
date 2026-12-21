"use client";

import { ASSET_LABELS, pct } from "@/lib/format";
import type { Asset, PlanResult } from "@/lib/types";
import { Button, Card, Chip, Notice, Table, Td, Th } from "./ui";

const ASSETS: Asset[] = ["equity", "debt", "gold"];

/** How much today's suggested split moves when the simulated futures are drawn again with other seeds. */
export default function StabilityCard({ result, onRun }: { result: PlanResult; onRun: (seeds: number) => void }) {
  const st = result.stability;
  if (!st) {
    const small = result.meta.leaves < 100;
    return (
      <Card
        title="How steady is today's asset split?"
        subtitle="Scenarios are random draws, so checking extra seeds verifies whether your allocation is robust."
      >
        <p className="text-sm text-slate-700">
          {small ? `This plan used only ${result.meta.leaves} futures, so the split can vary across seeds. ` : ""}
          Run a stability check to re-solve the exact same plan on 3 independent scenario trees and measure allocation spread.
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-3 print:hidden">
          <Button variant="secondary" onClick={() => onRun(3)}>
            Run stability check (3 extra solves)
          </Button>
          <span className="text-xs text-slate-500">Takes ~4× the first solve time.</span>
        </div>
      </Card>
    );
  }
  const stable = st.verdict === "stable";
  return (
    <Card
      title="How steady is today's asset split?"
      subtitle={`Same plan solved ${st.runs} times on independent scenario trees (${result.meta.leaves} futures each)`}
      action={<Chip tone={stable ? "green" : "amber"}>{stable ? "Steady" : "Varies"}</Chip>}
    >
      <Table caption="Suggested share of each asset in every solve">
        <thead>
          <tr>
            <Th>Asset</Th>
            {st.seeds.map((s, i) => (
              <Th key={s} align="right">
                {i === 0 ? "Your plan" : `Solve ${i + 1}`}
              </Th>
            ))}
            <Th align="right">Range</Th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {ASSETS.map((a) => {
            const d = st.asset_split[a];
            const wide = d.spread > st.threshold;
            return (
              <tr key={a} className="hover:bg-slate-50/70">
                <Td strong>{ASSET_LABELS[a]}</Td>
                {d.values.map((v, i) => (
                  <Td key={i} align="right">
                    {pct(v)}
                  </Td>
                ))}
                <Td align="right">
                  <span className={wide ? "font-semibold text-amber-800" : ""}>
                    {pct(d.min)}–{pct(d.max)}
                  </span>
                </Td>
              </tr>
            );
          })}
        </tbody>
      </Table>
      <div className="mt-3">
        <Notice kind={stable ? "info" : "warn"}>{st.message}</Notice>
      </div>
      <p className="mt-2 text-xs text-slate-500">
        Threshold: {Math.round(st.threshold * 100)} percentage points. Funding chances shifted by at most{" "}
        {Math.round(Math.max(0, ...Object.values(st.p_fully_funded).map((g) => g.max - g.min)) * 100)} percentage points.
      </p>
    </Card>
  );
}
