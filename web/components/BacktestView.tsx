"use client";

import { useEffect, useMemo, useState } from "react";
import { getBacktest } from "@/lib/api";
import { inr, num, pct, strategyColor } from "@/lib/format";
import type { Backtest, BacktestGoalRow, ByStartRow, HouseholdResults } from "@/lib/types";
import { ChartBarIcon } from "./Icons";
import Plot from "./Plot";
import { Card, Notice, Stat, Table, Td, Th } from "./ui";

const uniq = <T,>(xs: T[]) => [...new Set(xs)];

function Heatmap({ rows, strategies }: { rows: BacktestGoalRow[]; strategies: string[] }) {
  const goals = uniq(rows.map((r) => r.goal));
  const z = strategies.map((s) => goals.map((g) => rows.find((r) => r.strategy === s && r.goal === g)?.success_rate ?? null));
  const data = [
    {
      type: "heatmap",
      x: goals,
      y: strategies,
      z,
      zmin: 0,
      zmax: 1,
      colorscale: [
        [0, "#f1f5f9"],
        [1, "#1d4ed8"],
      ],
      showscale: false,
      text: z.map((row) => row.map((v) => (v === null ? "" : v.toFixed(2)))),
      texttemplate: "%{text}",
      hovertemplate: "%{y} · %{x}: %{z:.0%} fully funded<extra></extra>",
    },
  ];
  return (
    <Plot
      data={data}
      layout={{ margin: { l: 190, r: 16, t: 8, b: 20 }, xaxis: { automargin: true, tickangle: -25 }, yaxis: { autorange: "reversed" } }}
      height={strategies.length * 44 + 150}
    />
  );
}

function StressChart({ rows, strategies }: { rows: ByStartRow[]; strategies: string[] }) {
  const starts = uniq(rows.map((r) => r.start)).sort();
  const data = strategies.map((s) => ({
    type: "bar",
    name: s,
    marker: { color: strategyColor(s) },
    x: starts.map((y) => `Start FY${y}`),
    y: starts.map((y) => rows.find((r) => r.strategy === s && r.start === y)?.score ?? null),
    hovertemplate: `${s}: %{y:.3f}<extra></extra>`,
  }));
  return <Plot data={data} layout={{ barmode: "group", yaxis: { range: [0, 1.02], title: { text: "priority-weighted funding score" } } }} height={320} />;
}

const pretty = (h: string) => h.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function HouseholdsCard({ h }: { h: HouseholdResults }) {
  const households = uniq(h.strategies.map((r) => r.household));
  const strategies = uniq(h.strategies.map((r) => r.strategy));
  const score = (hh: string, s: string) => h.strategies.find((r) => r.household === hh && r.strategy === s);
  const focus = "Rolling SP";
  const benchmark = "Fixed 60/40";
  const gap = (hh: string) => h.paired.find((p) => p.household === hh && p.versus === benchmark);
  const blended = (hh: string) => h.blended.find((r) => r.household === hh && r.strategy.startsWith("SP"));
  const longrun = (hh: string) => h.longrun.find((r) => r.household === hh && r.strategy.startsWith("SP"));
  const hasBlend = h.blended.length > 0;
  const hasLong = h.longrun.length > 0;
  const data = strategies.map((s) => ({
    type: "bar",
    name: s,
    marker: { color: strategyColor(s) },
    x: households.map(pretty),
    y: households.map((hh) => score(hh, s)?.score ?? null),
    hovertemplate: `${s}: %{y:.3f}<extra></extra>`,
  }));
  const avg = (s: string) => households.reduce((t, hh) => t + (score(hh, s)?.score ?? 0), 0) / Math.max(1, households.length);
  const behind = households.filter((hh) => (gap(hh)?.mean_diff ?? 0) < -0.005);
  const level = households.filter((hh) => Math.abs(gap(hh)?.mean_diff ?? 1) <= 0.005);
  const ahead = households.filter((hh) => (gap(hh)?.mean_diff ?? 0) > 0.005);
  const signed = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(3)}`;
  return (
    <Card id="households" title="Across six distinct households" subtitle="The same five strategies replayed across age, wealth, goals, and horizon archetypes">
      <ul className="list-disc space-y-1 pl-5 text-sm leading-6 text-slate-700">
        <li>
          {focus} vs {benchmark}: ahead by &gt;0.005 in {ahead.length} of {households.length}, level in {level.length}, behind in {behind.length}
          {behind.length > 0 ? ` (${behind.map(pretty).join(", ")})` : ""}.
        </li>
        <li>Average score across {households.length} households: {strategies.map((s) => `${s} ${num(avg(s))}`).join("; ")}.</li>
      </ul>
      <div className="mt-4">
        <Plot
          data={data}
          layout={{ barmode: "group", yaxis: { range: [0, 1.05], title: { text: "priority-weighted funding score" } }, margin: { l: 56, r: 16, t: 8, b: 90 } }}
          height={340}
        />
      </div>
      <div className="mt-4">
        <Table caption="Score and share of paths with every high-priority goal funded, by household">
          <thead>
            <tr>
              <Th>Household</Th>
              {strategies.map((s) => (
                <Th key={s} align="right">
                  {s}
                </Th>
              ))}
              {hasBlend && <Th align="right">SP, blended</Th>}
              {hasLong && <Th align="right">SP, long-run</Th>}
              <Th align="right">SP − 60/40 (± s.e.)</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {households.map((hh) => {
              const g = gap(hh);
              return (
                <tr key={hh} className="hover:bg-slate-50/70">
                  <Td strong>
                    <span title={h.descriptions[hh] ?? ""}>{pretty(hh)}</span>
                  </Td>
                  {strategies.map((s) => {
                    const r = score(hh, s);
                    return (
                      <Td key={s} align="right">
                        {r ? `${num(r.score)} · ${pct(r.hp_all_funded)}` : "–"}
                      </Td>
                    );
                  })}
                  {hasBlend && <Td align="right">{blended(hh) ? `${num(blended(hh)!.score)} · ${pct(blended(hh)!.hp_all_funded)}` : "–"}</Td>}
                  {hasLong && <Td align="right">{longrun(hh) ? `${num(longrun(hh)!.score)} · ${pct(longrun(hh)!.hp_all_funded)}` : "–"}</Td>}
                  <Td align="right">
                    {g ? (
                      <span className={`font-semibold ${g.mean_diff >= 0 ? "text-emerald-700" : "text-red-700"}`}>
                        {signed(g.mean_diff)}
                        {g.se_across_starts !== null ? ` (±${g.se_across_starts.toFixed(3)})` : ""}
                      </span>
                    ) : (
                      "–"
                    )}
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      </div>
      {hasBlend && (
        <p className="mt-3 text-xs text-slate-500">
          Historical SP uses the historical bootstrap as-is; blended shifts mean returns halfway toward long-run views (11/7/7%); long-run goes all the way.
        </p>
      )}
      <dl className="mt-3 space-y-1 text-xs text-slate-600">
        {households.map((hh) => (
          <div key={hh}>
            <dt className="inline font-semibold text-slate-800">{pretty(hh)}: </dt>
            <dd className="inline">{h.descriptions[hh] ?? ""}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

export default function BacktestView() {
  const [d, setD] = useState<Backtest | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    getBacktest()
      .then(setD)
      .catch((e: Error) => setErr(e.message));
  }, []);

  const strategies = useMemo(() => (d ? d.strategy.map((s) => s.strategy) : []), [d]);

  if (err)
    return (
      <Notice kind="error" title="Could not load backtest results">
        {err}
        {"\n"}Start the API (<code className="rounded bg-red-100 px-1">python -m uvicorn src.api.main:app --port 8000</code>) and ensure{" "}
        <code className="rounded bg-red-100 px-1">scripts/stage4_report.py</code> outputs exist.
      </Notice>
    );
  if (!d)
    return (
      <div className="space-y-4 py-8">
        <div className="h-24 animate-pulse rounded-2xl bg-slate-200/70" />
        <div className="grid gap-4 sm:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-24 animate-pulse rounded-xl bg-slate-200/60" />
          ))}
        </div>
        <div className="h-72 animate-pulse rounded-2xl bg-slate-200/60" />
      </div>
    );

  const overview = [
    {
      type: "bar",
      name: "Funding score",
      x: d.strategy.map((s) => s.strategy),
      y: d.strategy.map((s) => s.score),
      marker: { color: d.strategy.map((s) => strategyColor(s.strategy)) },
      hovertemplate: "%{x}: %{y:.3f}<extra>score</extra>",
    },
    {
      type: "bar",
      name: "All high-priority goals funded",
      x: d.strategy.map((s) => s.strategy),
      y: d.strategy.map((s) => s.hp_all_funded),
      marker: { color: d.strategy.map((s) => strategyColor(s.strategy)), pattern: { shape: "/" } },
      hovertemplate: "%{x}: %{y:.0%}<extra>high-priority funded</extra>",
    },
  ];
  const byStart = strategies.map((s) => {
    const r = d.by_start.filter((x) => x.strategy === s).sort((a, b) => a.start - b.start);
    return {
      type: "scatter",
      mode: "lines+markers",
      name: s,
      x: r.map((x) => `FY${x.start}`),
      y: r.map((x) => x.score),
      line: { color: strategyColor(s), width: 2.5 },
      hovertemplate: `${s}: %{y:.3f}<extra></extra>`,
    };
  });

  const focus = d.paired[0]?.strategy ?? "Rolling SP";
  const byScore = [...d.strategy].sort((a, b) => b.score - a.score);
  const focusRank = byScore.findIndex((s) => s.strategy === focus) + 1;
  const focusRow = d.strategy.find((s) => s.strategy === focus);
  const focusGoals = d.goals.filter((g) => g.strategy === focus && g.success_rate !== null);
  const weakest = [...focusGoals].sort((a, b) => (a.success_rate ?? 1) - (b.success_rate ?? 1))[0];
  const bestOther = weakest
    ? d.goals
        .filter((g) => g.goal === weakest.goal && g.strategy !== focus && g.success_rate !== null)
        .sort((a, b) => (b.success_rate ?? 0) - (a.success_rate ?? 0))[0]
    : undefined;
  const allHP = d.strategy.filter((s) => s.hp_all_funded >= 0.999).map((s) => s.strategy);
  const signed = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(3)}`;

  const sensNames = d.sensitivity.map((s) => s.strategy);
  const sens = [
    {
      type: "bar",
      orientation: "h",
      y: [...sensNames].reverse(),
      x: [...d.sensitivity].reverse().map((s) => s.score),
      marker: { color: "#2563eb" },
      hovertemplate: "%{y}: %{x:.3f}<extra></extra>",
    },
  ];
  const sensMin = Math.min(...d.sensitivity.map((s) => s.score));

  return (
    <div className="space-y-6 animate-fade-up">
      <div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700 ring-1 ring-blue-200/80">
          <ChartBarIcon className="size-3.5" />
          Stage 4 Rolling Out-of-Sample Evaluation
        </span>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">Backtest results</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-600 sm:text-base">
          How the rolling stochastic programme compares with four baselines across 10-year historical Indian market windows (FY2008–FY2016 starts), with realised returns and inflation.
        </p>
      </div>

      {/* KPI strip */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {byScore[0] && (
          <Stat label="Highest overall score" value={num(byScore[0].score)} hint={byScore[0].strategy} tone="blue" />
        )}
        {focusRow && (
          <Stat label={`${focus} score`} value={num(focusRow.score)} hint={`Rank ${focusRank} of ${byScore.length}`} />
        )}
        {focusRow && (
          <Stat
            label="SP high-priority funded"
            value={pct(focusRow.hp_all_funded)}
            hint="paths funding all critical goals"
            tone="green"
          />
        )}
        <Stat
          label="Paths evaluated"
          value={`${d.strategy[0]?.paths ?? 0}`}
          hint={`${d.paired[0]?.starts ?? 9} overlapping 10-yr windows`}
          tone="slate"
        />
      </div>

      <Card title="Key empirical takeaways" subtitle="Generated directly from the precomputed Stage 4 tables">
        <ul className="list-disc space-y-2 pl-5 text-sm leading-6 text-slate-700">
          {byScore[0] && focusRow && (
            <li>
              Highest overall funding score: <strong>{byScore[0].strategy}</strong> ({num(byScore[0].score)}).{" "}
              {focus === byScore[0].strategy ? (
                <>{focus} ranks first.</>
              ) : (
                <>
                  {focus} scores {num(focusRow.score)} (rank {focusRank} of {byScore.length}).
                </>
              )}
            </li>
          )}
          {d.paired.length > 0 && (
            <li>
              Paired difference on identical paths ({focus} minus baseline ± start-year s.e.):{" "}
              {d.paired.map((p, i) => (
                <span key={p.versus}>
                  {i > 0 ? "; " : ""}
                  {p.versus}{" "}
                  <strong className={p.mean_diff >= 0 ? "text-emerald-700" : "text-red-700"}>{signed(p.mean_diff)}</strong>
                  {p.se_across_starts !== null ? ` (±${p.se_across_starts.toFixed(3)})` : ""}
                </span>
              ))}
              .
            </li>
          )}
          {weakest && (
            <li>
              {focus}&apos;s weakest goal is <strong>{weakest.goal}</strong>: fully funded in {pct(weakest.success_rate)} of paths
              {bestOther ? ` vs ${pct(bestOther.success_rate)} for ${bestOther.strategy}` : ""}.
            </li>
          )}
          {allHP.length > 0 && <li>Every high-priority goal was fully funded on 100% of paths by: {allHP.join(", ")}.</li>}
        </ul>
      </Card>

      <Notice kind="warn" title="Important caveats before quoting numbers">
        {d.notes.map((n, i) => (
          <span key={i} className="block">
            • {n}
          </span>
        ))}
      </Notice>

      <nav aria-label="Sections on this page" className="flex flex-wrap gap-2 text-sm">
        {[
          ["comparison", "Comparison"],
          ["by-goal", "By goal"],
          ["paired", "Head-to-head"],
          ...(d.households ? [["households", "Other households"]] : []),
          ["stress", "Stress tests"],
          ["sensitivity", "Sensitivity"],
        ].map(([id, label]) => (
          <a
            key={id}
            href={`#${id}`}
            className="rounded-full border border-slate-200 bg-white px-3.5 py-1.5 font-medium text-slate-700 shadow-2xs transition hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
          >
            {label}
          </a>
        ))}
      </nav>

      <Card id="comparison" title="Strategy comparison" subtitle="Priority-weighted funding score (1 = every goal fully funded when needed)">
        <Plot data={overview} layout={{ barmode: "group", yaxis: { range: [0, 1.05] }, margin: { l: 48, r: 16, t: 8, b: 90 } }} height={330} />
        <div className="mt-4">
          <Table>
            <thead>
              <tr>
                <Th>Strategy</Th>
                <Th align="right">Score</Th>
                <Th align="right">HP all funded</Th>
                <Th align="right">Worst-10% shortfall</Th>
                <Th align="right">Terminal (median)</Th>
                <Th align="right">Terminal (5th pct)</Th>
                <Th align="right">Turnover</Th>
                <Th align="right">Tax paid</Th>
                <Th align="right">Eq / Debt / Gold</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {d.strategy.map((s) => (
                <tr key={s.strategy} className="hover:bg-slate-50/70">
                  <Td strong>{s.strategy}</Td>
                  <Td align="right">{num(s.score)}</Td>
                  <Td align="right">{pct(s.hp_all_funded)}</Td>
                  <Td align="right">{pct(s.cvar_weighted_shortfall, 1)}</Td>
                  <Td align="right">{inr(s.terminal_real_median)}</Td>
                  <Td align="right">{inr(s.terminal_real_p05)}</Td>
                  <Td align="right">{pct(s.turnover, 1)}</Td>
                  <Td align="right">{inr(s.tax_paid)}</Td>
                  <Td align="right">
                    {pct(s.equity)} / {pct(s.debt)} / {pct(s.gold)}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card id="by-goal" title="Share of paths where each goal is funded">
          <Heatmap rows={d.goals} strategies={strategies} />
        </Card>
        <Card title="Funding score by start year" subtitle="Windows starting right before the 2008 crash are the toughest">
          <Plot data={byStart} layout={{ yaxis: { range: [0, 1.02] } }} height={Math.max(300, strategies.length * 44 + 90)} />
        </Card>
      </div>

      <Card id="paired" title="Rolling SP vs. each baseline on identical paths" subtitle="Standard errors are computed across start years due to overlapping windows">
        <Table>
          <thead>
            <tr>
              <Th>Versus</Th>
              <Th align="right">Mean diff</Th>
              <Th align="right">± s.e.</Th>
              <Th align="right">SP better</Th>
              <Th align="right">Tie</Th>
              <Th align="right">Starts</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {d.paired.map((p) => (
              <tr key={p.versus} className="hover:bg-slate-50/70">
                <Td strong>{p.versus}</Td>
                <Td align="right">
                  <span className={`font-semibold ${p.mean_diff >= 0 ? "text-emerald-700" : "text-red-700"}`}>
                    {p.mean_diff >= 0 ? "+" : ""}
                    {num(p.mean_diff)}
                  </span>
                </Td>
                <Td align="right">{num(p.se_across_starts)}</Td>
                <Td align="right">{pct(p.win_rate)}</Td>
                <Td align="right">{pct(p.tie_rate)}</Td>
                <Td align="right">{p.starts}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </Card>

      {d.households && <HouseholdsCard h={d.households} />}

      <Card id="stress" title="Crash-window stress tests" subtitle="Starts right before the 2008 GFC (FY2007) and 2020 COVID shock (FY2019)">
        <StressChart rows={d.stress} strategies={strategies} />
      </Card>

      <Card id="sensitivity" title="Sensitivity analysis" subtitle="Varying risk limits, priorities, CPI assumptions, and expected return views">
        <div className="grid gap-5 lg:grid-cols-2">
          <Plot
            data={sens}
            layout={{ margin: { l: 190, r: 16, t: 8, b: 36 }, xaxis: { range: [Math.max(0, sensMin - 0.03), 1] } }}
            height={d.sensitivity.length * 36 + 60}
          />
          <Table>
            <thead>
              <tr>
                <Th>Variant</Th>
                <Th align="right">Score</Th>
                <Th align="right">HP funded</Th>
                <Th align="right">Gold</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {d.sensitivity.map((s) => (
                <tr key={s.strategy} className="hover:bg-slate-50/70">
                  <Td strong>{s.strategy}</Td>
                  <Td align="right">{num(s.score)}</Td>
                  <Td align="right">{pct(s.hp_all_funded)}</Td>
                  <Td align="right">{pct(s.gold)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      </Card>
    </div>
  );
}
