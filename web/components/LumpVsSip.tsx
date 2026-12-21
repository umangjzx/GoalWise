"use client";

import { useState } from "react";
import { compareLumpVsSip } from "@/lib/api";
import { inr, pct } from "@/lib/format";
import { useReveal } from "@/lib/useReveal";
import type { LumpVsSipRequest, LumpVsSipResult, SipRow } from "@/lib/types";
import AdviserCard from "./AdviserCard";
import FeedbackPrompt from "./FeedbackPrompt";
import Plot from "./Plot";
import Verdict from "./Verdict";
import { Button, Card, Chip, MoneyField, Notice, NumField, SegmentedControl, SelectField, Stat, Table, Td, Th } from "./ui";

type Mix = LumpVsSipRequest["mix"];
const MIXES: { value: Mix; label: string }[] = [
  { value: "balanced", label: "Balanced: 40% equity, 50% debt, 10% gold" },
  { value: "growth", label: "Growth: 70% equity, 20% debt, 10% gold" },
  { value: "equity", label: "All equity: stocks / index fund" },
  { value: "safe", label: "Safe: debt funds, FD-like" },
];

function takeaway(r: LumpVsSipResult, s: SipRow): string[] {
  const lumpWins = s.prob_lump_ahead;
  const out: string[] = [];
  out.push(
    `Investing everything at once finished ahead in ${pct(lumpWins)} of the 4,000 futures; staggering over ${s.months} months finished ahead in ${pct(1 - lumpWins)}.`,
  );
  if (s.avg_gain_when_lump_ahead > 0 || s.avg_loss_when_lump_behind > 0) {
    out.push(
      `When lump sum won, it led by ~${inr(s.avg_gain_when_lump_ahead)} on average; when SIP won, lump sum trailed by ~${inr(s.avg_loss_when_lump_behind)}.`,
    );
  }
  out.push(
    `First-year downside risk (below starting sum after 12 months): ${pct(r.lump.prob_below_start_after_1y)} for lump sum vs ${pct(s.prob_below_start_after_1y)} for the ${s.months}-month STP/SIP.`,
  );
  return out;
}

export default function LumpVsSip() {
  const [amount, setAmount] = useState(600_000);
  const [years, setYears] = useState(10);
  const [mix, setMix] = useState<Mix>("balanced");
  const [returnView, setReturnView] = useState<"historical" | "blended" | "longrun">("blended");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<LumpVsSipResult | null>(null);
  const resultsRef = useReveal<HTMLDivElement>(res);
  const [pick, setPick] = useState(12);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const r = await compareLumpVsSip({ amount, years: Math.round(years), mix, annual_fee: 0.005, return_view: returnView });
      setRes(r);
      if (!r.sips.some((s) => s.months === pick)) setPick(r.sips[r.sips.length - 1].months);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const s = res?.sips.find((x) => x.months === pick) ?? res?.sips[0];

  return (
    <div className="space-y-6">
      <Card
        title="Lump sum all at once, or staggered SIP?"
        subtitle="Compare investing a windfall today versus staggering it monthly over 3–24 months (while the remainder waits in a debt fund)."
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <MoneyField label="Sum available today" value={amount} onChange={setAmount} />
          <NumField label="Total holding horizon" value={years} onChange={setYears} min={1} max={30} step="1" suffix="years" />
          <SelectField label="Target portfolio mix" value={mix} onChange={(v) => setMix(v as Mix)} options={MIXES} />
          <div className="text-sm">
            <span className="block font-medium text-slate-800">Return view</span>
            <div className="mt-1.5">
              <SegmentedControl
                label="Return view"
                value={returnView}
                onChange={setReturnView}
                options={[
                  { value: "blended", label: "Blended" },
                  { value: "longrun", label: "Long-run" },
                  { value: "historical", label: "Historical" },
                ]}
              />
            </div>
          </div>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          Includes 0.5% annual fund cost. Uninvested cash during the SIP period earns short-term debt returns.
        </p>
        {error && (
          <div className="mt-4">
            <Notice kind="error">{error}</Notice>
          </div>
        )}
        <div className="mt-5">
          <Button variant="primary" onClick={run} disabled={busy}>
            {busy ? "Simulating 4,000 paths…" : "Compare lump sum vs SIP"}
          </Button>
        </div>
      </Card>

      {res && s && (
        <div ref={resultsRef} className="scroll-mt-20 space-y-5 animate-fade-up">
          <Verdict
            tone={s.prob_lump_ahead >= 0.6 ? "blue" : s.prob_lump_ahead <= 0.4 ? "green" : "amber"}
            headline={
              s.prob_lump_ahead >= 0.6
                ? "Investing it all now usually comes out ahead"
                : s.prob_lump_ahead <= 0.4
                  ? `Spreading it over ${s.months} months usually comes out ahead`
                  : "Too close to call: choose on how a bad first year would feel"
            }
            chip={`Lump sum ahead in ${pct(s.prob_lump_ahead)} of futures`}
          >
            <p>
              The price of staggering over {s.months} months is a median gap of{" "}
              <strong>
                {s.median_gap >= 0 ? inr(s.median_gap) : `${inr(Math.abs(s.median_gap))} in your favour`}
              </strong>
              {s.median_gap >= 0 ? " in the lump sum's favour" : ""}. What it buys is a smaller chance of being below your starting sum after a year:{" "}
              <strong>{pct(s.prob_below_start_after_1y)}</strong> instead of <strong>{pct(res.lump.prob_below_start_after_1y)}</strong>.
            </p>
            <p className="text-slate-700">
              If you would stay calm through an early fall, the lump sum has the better odds. If a loss in the first year would make you sell, staggering is the cheaper way to
              avoid that.
            </p>
          </Verdict>

          <Card title="Win-rate trade-off" subtitle={`${res.mix_label} · Compare lump sum against spreading over:`}>
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Months to spread over">
              {res.sips.map((x) => (
                <button
                  key={x.months}
                  type="button"
                  role="radio"
                  aria-checked={pick === x.months}
                  onClick={() => setPick(x.months)}
                  className={`rounded-xl border px-3.5 py-2 text-sm transition-all ${
                    pick === x.months
                      ? "border-slate-900 bg-slate-900 font-semibold text-white"
                      : "border-slate-300 bg-white text-slate-800 hover:bg-slate-50"
                  }`}
                >
                  {x.months} months
                </button>
              ))}
            </div>

            {/* Visual Win-Rate Bar */}
            <div className="mt-4">
              <div className="mb-1.5 flex justify-between text-xs font-semibold">
                <span className="text-blue-700">Lump sum ahead: {pct(s.prob_lump_ahead)}</span>
                <span className="text-violet-700">{s.months}-mo SIP ahead: {pct(1 - s.prob_lump_ahead)}</span>
              </div>
              <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-100">
                <div className="bg-blue-600 transition-all" style={{ width: `${s.prob_lump_ahead * 100}%` }} />
                <div className="bg-violet-600 transition-all" style={{ width: `${(1 - s.prob_lump_ahead) * 100}%` }} />
              </div>
            </div>

            <ul className="mt-4 list-disc space-y-1.5 pl-5 text-sm text-slate-800">
              {takeaway(res, s).map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
            <div className="mt-4 rounded-xl bg-slate-50 p-4 text-sm text-slate-700">
              <strong>How to interpret:</strong> Because markets rise more often than they fall, lump sum finishes higher on average. Staggering via SIP reduces the chance of sharp early regret if a crash happens right after you invest.
            </div>
          </Card>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Lump sum: typical" value={inr(res.lump.p50)} hint="today's buying power" tone="blue" />
            <Stat label={`${s.months}-mo SIP: typical`} value={inr(s.p50)} hint="today's buying power" tone="violet" />
            <Stat label="Lump sum: bad (10th pct)" value={inr(res.lump.p10)} hint="1 in 10 worse" tone="amber" />
            <Stat label={`${s.months}-mo SIP: bad (10th pct)`} value={inr(s.p10)} hint="1 in 10 worse" tone="amber" />
          </div>

          <Card title="Outcome spread side by side" subtitle="Dots = median; whiskers = 10th to 90th percentile in today's rupees.">
            <Plot
              height={300}
              label="Range of outcomes for the lump sum and each SIP length"
              data={[
                {
                  x: ["Lump sum", ...res.sips.map((x) => `${x.months}-mo SIP`)],
                  y: [res.lump.p50, ...res.sips.map((x) => x.p50)],
                  mode: "markers",
                  marker: { size: 12, color: "#2563eb" },
                  error_y: {
                    type: "data",
                    symmetric: false,
                    thickness: 2.5,
                    color: "#93c5fd",
                    array: [res.lump.p90 - res.lump.p50, ...res.sips.map((x) => x.p90 - x.p50)],
                    arrayminus: [res.lump.p50 - res.lump.p10, ...res.sips.map((x) => x.p50 - x.p10)],
                  },
                  hovertemplate: "%{x}: typical ₹%{y:,.0f}<extra></extra>",
                },
              ]}
              layout={{ margin: { l: 64, r: 16, t: 16, b: 50 }, yaxis: { tickformat: "~s", title: { text: "Value in today's money (₹)" } } }}
            />
          </Card>

          <Card title="Complete comparison table">
            <Table caption="Lump sum versus each SIP length">
              <thead>
                <tr>
                  <Th>Spread over</Th>
                  <Th align="right">Lump sum ahead</Th>
                  <Th align="right">Median gap (lump − SIP)</Th>
                  <Th align="right">1-yr loss risk: lump</Th>
                  <Th align="right">1-yr loss risk: SIP</Th>
                  <Th align="right">Worst 10%: lump</Th>
                  <Th align="right">Worst 10%: SIP</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {res.sips.map((x) => (
                  <tr key={x.months} className={x.months === pick ? "bg-blue-50/70" : "hover:bg-slate-50/70"}>
                    <Td strong>{x.months} months</Td>
                    <Td align="right">
                      <Chip tone={x.prob_lump_ahead >= 0.5 ? "blue" : "violet"}>{pct(x.prob_lump_ahead)}</Chip>
                    </Td>
                    <Td align="right">
                      {x.median_gap >= 0 ? "+" : "−"}
                      {inr(Math.abs(x.median_gap))}
                    </Td>
                    <Td align="right">{pct(res.lump.prob_below_start_after_1y)}</Td>
                    <Td align="right">{pct(x.prob_below_start_after_1y)}</Td>
                    <Td align="right">{inr(res.lump.worst_tenth_average)}</Td>
                    <Td align="right">{inr(x.worst_tenth_average)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </Card>

          <AdviserCard
            summary={[
              `Deciding how to invest ${inr(amount)} for ${Math.round(years)} years (${res.mix_label}).`,
              `All at once finished ahead of a ${s.months}-month SIP in ${pct(s.prob_lump_ahead)} of simulated futures; the chance of being below the start after a year was ${pct(res.lump.prob_below_start_after_1y)} against ${pct(s.prob_below_start_after_1y)}.`,
            ]}
          />

          <FeedbackPrompt page="lump" />

          <Card title="Assumptions">
            <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
              {res.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
              {res.meta.return_assumption && <li>Return view: {res.meta.return_assumption}.</li>}
            </ul>
            <p className="mt-3 text-xs text-slate-500">{res.disclaimer}</p>
          </Card>
        </div>
      )}
    </div>
  );
}
