"use client";

import { useId, useState } from "react";
import { ASSET_COLORS, ASSET_LABELS, inr, pct } from "@/lib/format";
import { fromTemplate, priorityWord, TEMPLATES, TYPE_HELP, TYPE_LABEL, TYPE_TONE, whenText } from "@/lib/goals";
import type { Asset, Defaults, GoalIn, GoalType, Holdings, Inflation, PlanRequest } from "@/lib/types";
import type { Issue, Step } from "@/lib/validate";
import CashflowFields from "./CashflowFields";
import MyFunds from "./MyFunds";
import { Button, Card, Chip, focusRing, HelpTip, MoneyField, NumField, SelectField, Table, Td, TextField, Th } from "./ui";

const INFLATION_OPTIONS: { value: Inflation; label: string }[] = [
  { value: "general", label: "General prices (CPI)" },
  { value: "education", label: "Education costs" },
  { value: "health", label: "Healthcare costs" },
  { value: "housing", label: "Housing costs" },
];
const STEPS = [
  { title: "Household", desc: "Age, surplus & holdings" },
  { title: "Goals", desc: "Targets, timing & priority" },
  { title: "Review & run", desc: "Sanity check & solver" },
] as const;
const ASSETS: Asset[] = ["equity", "debt", "gold"];

type Err = (field: string) => string | undefined;

// ------------------------------------------------------------------------------------------------ step bar
export function StepBar({
  step,
  onStep,
  issues,
  shown,
  visited,
}: {
  step: Step;
  onStep: (s: Step) => void;
  issues: Issue[];
  shown: boolean[];
  visited: boolean[];
}) {
  return (
    <nav aria-label="Plan steps">
      <ol className="grid grid-cols-3 gap-2">
        {STEPS.map((s, i) => {
          const bad = shown[i] && issues.some((x) => x.step === i);
          const done = visited[i] && !issues.some((x) => x.step === i) && i !== step;
          const active = i === step;
          return (
            <li key={s.title} className="min-w-0">
              <button
                type="button"
                onClick={() => onStep(i as Step)}
                aria-current={active ? "step" : undefined}
                className={`flex w-full items-center gap-2.5 rounded-xl border px-3 py-2.5 text-left transition-all ${focusRing} ${
                  active
                    ? "border-blue-600 bg-blue-50/80 text-blue-950 shadow-xs"
                    : bad
                      ? "border-red-300 bg-red-50/80 text-red-950"
                      : "border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50"
                }`}
              >
                <span
                  aria-hidden
                  className={`inline-flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                    active
                      ? "bg-blue-600 text-white"
                      : bad
                        ? "bg-red-600 text-white"
                        : done
                          ? "bg-emerald-600 text-white"
                          : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {bad ? "!" : done ? "✓" : i + 1}
                </span>
                <span className="min-w-0">
                  <span className="block truncate text-sm font-semibold">{s.title}</span>
                  <span className="hidden truncate text-[11px] text-slate-500 sm:block">{s.desc}</span>
                </span>
                {bad && <span className="sr-only">has problems</span>}
                {done && <span className="sr-only">complete</span>}
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

// ------------------------------------------------------------------------------------------------ step 1
function HoldingsFields({
  title,
  value,
  onChange,
  err,
  path,
  showSplit,
}: {
  title: string;
  value: Holdings;
  onChange: (h: Holdings) => void;
  err: Err;
  path: string;
  showSplit?: boolean;
}) {
  const total = (value.equity || 0) + (value.debt || 0) + (value.gold || 0);
  return (
    <fieldset>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <legend className="text-sm font-semibold text-slate-800">{title}</legend>
        {showSplit && total > 0 && (
          <span className="text-xs font-semibold tabular-nums text-slate-600">Total: {inr(total)}</span>
        )}
      </div>
      <div className="mt-2 grid gap-3 sm:grid-cols-3">
        {(["equity", "debt", "gold"] as const).map((a) => (
          <MoneyField
            key={a}
            label={a === "equity" ? "Equity (stocks, equity funds)" : a === "debt" ? "Debt (FDs, bonds, debt funds)" : "Gold"}
            value={value[a]}
            onChange={(v) => onChange({ ...value, [a]: v })}
            field={`${path}.${a}`}
            error={err(`${path}.${a}`)}
          />
        ))}
      </div>
      {showSplit && total > 0 && (
        <div className="mt-3 rounded-xl bg-slate-50 p-3">
          <div className="flex h-2 w-full overflow-hidden rounded-full bg-slate-200">
            {ASSETS.map((a) => (
              <div
                key={a}
                style={{ width: `${((value[a] || 0) / total) * 100}%`, background: ASSET_COLORS[a] }}
              />
            ))}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-4 text-xs text-slate-600">
            {ASSETS.map((a) => (
              <span key={a} className="inline-flex items-center gap-1.5">
                <span className="size-2 rounded-full" style={{ background: ASSET_COLORS[a] }} />
                {ASSET_LABELS[a]} {pct((value[a] || 0) / total)}
              </span>
            ))}
          </div>
        </div>
      )}
    </fieldset>
  );
}

function HouseholdStep({ value, onChange, err }: { value: PlanRequest; onChange: (r: PlanRequest) => void; err: Err }) {
  const hh = value.household;
  const [basisOn, setBasisOn] = useState(!!hh.initial_basis);
  const set = (patch: Partial<typeof hh>) => onChange({ ...value, household: { ...hh, ...patch } });
  const basisId = useId();
  return (
    <div className="space-y-4 animate-fade-up">
      <Card title="About your household" subtitle="Amounts are in rupees. Goal amounts later are in today's prices.">
        <div className="grid gap-4 sm:grid-cols-3">
          <NumField
            label="Your age"
            value={hh.age}
            onChange={(v) => set({ age: Math.round(v) })}
            step="1"
            min={18}
            max={80}
            suffix="yrs"
            field="household.age"
            error={err("household.age")}
          />
          <MoneyField
            label="Money you can invest this year"
            value={hh.surplus}
            onChange={(v) => set({ surplus: v })}
            field="household.surplus"
            error={err("household.surplus")}
            help={
              <HelpTip label="investable surplus">
                What you can put into investments over the next 12 months after expenses and emergency savings.
              </HelpTip>
            }
          />
          <NumField
            label="Yearly increase in that amount"
            value={hh.step_up}
            onChange={(v) => set({ step_up: v })}
            scale={100}
            suffix="%"
            step="0.5"
            min={-0.2}
            max={0.5}
            field="household.step_up"
            error={err("household.step_up")}
            hint="SIP step-up or expected salary growth."
            help={
              <HelpTip label="yearly increase">
                How much more you expect to invest each year than the year before.
              </HelpTip>
            }
          />
        </div>
        <div className="mt-6 space-y-4 border-t border-slate-100 pt-5">
          <HoldingsFields
            title="What you already have invested"
            value={hh.initial_wealth}
            onChange={(h) => set({ initial_wealth: h })}
            err={err}
            path="household.initial_wealth"
            showSplit
          />
          {err("household.initial_wealth") && (
            <p className="text-xs font-medium text-red-700">{err("household.initial_wealth")}</p>
          )}
          <MyFunds
            onApply={(t, mode) =>
              set({
                initial_wealth:
                  mode === "add"
                    ? { equity: hh.initial_wealth.equity + t.equity, debt: hh.initial_wealth.debt + t.debt, gold: hh.initial_wealth.gold + t.gold }
                    : t,
              })
            }
          />
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/60 p-3.5">
            <label htmlFor={basisId} className="flex items-start gap-2.5 text-sm text-slate-800">
              <input
                id={basisId}
                type="checkbox"
                checked={basisOn}
                className={`mt-0.5 size-4 rounded accent-blue-600 ${focusRing}`}
                onChange={(e) => {
                  setBasisOn(e.target.checked);
                  set({ initial_basis: e.target.checked ? { ...hh.initial_wealth } : null });
                }}
              />
              <span>
                <span className="font-medium">I know what I paid for these investments (cost basis)</span>
                <span className="block text-xs text-slate-500">
                  Used to estimate capital gains tax if they are sold to rebalance. Without it the plan assumes no gains.
                </span>
              </span>
            </label>
            {basisOn && hh.initial_basis && (
              <div className="mt-3.5 border-t border-slate-200/80 pt-3.5">
                <HoldingsFields
                  title="Original cost basis (what you paid)"
                  value={hh.initial_basis}
                  onChange={(h) => set({ initial_basis: h })}
                  err={err}
                  path="household.initial_basis"
                />
              </div>
            )}
          </div>
        </div>
      </Card>
      <CashflowFields household={hh} onChange={set} err={err} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ step 2
function GoalEditor({
  goal,
  age,
  onChange,
  onRemove,
  canRemove,
  err,
  p,
}: {
  goal: GoalIn;
  age: number;
  onChange: (g: GoalIn) => void;
  onRemove: () => void;
  canRemove: boolean;
  err: Err;
  p: string;
}) {
  const set = (patch: Partial<GoalIn>) => onChange({ ...goal, ...patch });
  const sliderId = useId();
  const changeType = (type: GoalType) => {
    const g: GoalIn = { ...goal, type };
    if (type === "RANDOM") {
      g.annual_prob = g.annual_prob ?? 0.05;
      g.year = null;
    } else {
      g.year = g.year ?? 5;
      g.annual_prob = null;
    }
    g.max_postpone = type === "FLEXIBLE" ? g.max_postpone || 1 : 0;
    if (type === "FLEXIBLE") g.postpone_penalty = g.postpone_penalty ?? 0.1;
    if (type === "RETIREMENT") g.retire_age = g.retire_age ?? Math.max(60, age + 1);
    onChange(g);
  };
  const yrs = goal.retire_age != null ? goal.retire_age - age : null;
  return (
    <div className="space-y-4 border-t border-slate-100 pt-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="Goal name" value={goal.name} onChange={(v) => set({ name: v })} field={`${p}.name`} error={err(`${p}.name`)} />
        <SelectField
          label="Type of goal"
          value={goal.type}
          onChange={(v) => changeType(v as GoalType)}
          options={(["FIXED", "FLEXIBLE", "RANDOM", "RETIREMENT"] as GoalType[]).map((t) => ({ value: t, label: TYPE_LABEL[t] }))}
        />
      </div>
      <p className="-mt-1.5 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">{TYPE_HELP[goal.type]}</p>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <MoneyField
          label={goal.type === "RETIREMENT" ? "Yearly spending in retirement" : "Amount needed"}
          value={goal.target}
          onChange={(v) => set({ target: v })}
          field={`${p}.target`}
          error={err(`${p}.target`)}
          hint={`${Number.isFinite(goal.target) && goal.target > 0 ? inr(goal.target) + " — " : ""}in today's prices`}
        />
        {goal.type === "FIXED" && (
          <NumField label="Needed in (years)" value={goal.year ?? NaN} onChange={(v) => set({ year: Math.round(v) })} step="1" min={0} max={40} suffix="yrs" field={`${p}.year`} error={err(`${p}.year`)} />
        )}
        {goal.type === "FLEXIBLE" && (
          <>
            <NumField label="Preferred in (years)" value={goal.year ?? NaN} onChange={(v) => set({ year: Math.round(v) })} step="1" min={0} max={40} suffix="yrs" field={`${p}.year`} error={err(`${p}.year`)} />
            <NumField label="Can wait up to (years)" value={goal.max_postpone ?? 0} onChange={(v) => set({ max_postpone: Math.round(v) })} step="1" min={0} max={5} suffix="yrs" field={`${p}.max_postpone`} error={err(`${p}.max_postpone`)} />
            <NumField
              label="Cost of waiting, per year"
              value={goal.postpone_penalty ?? 0.1}
              onChange={(v) => set({ postpone_penalty: v })}
              scale={100}
              suffix="%"
              step="1"
              min={0}
              max={1}
              hint="share of the goal's value considered lost"
            />
          </>
        )}
        {goal.type === "RANDOM" && (
          <NumField
            label="Chance in any one year"
            value={goal.annual_prob ?? NaN}
            onChange={(v) => set({ annual_prob: v })}
            scale={100}
            suffix="%"
            step="0.5"
            min={0}
            max={1}
            field={`${p}.annual_prob`}
            error={err(`${p}.annual_prob`)}
            hint="Can occur at most once."
          />
        )}
        {goal.type === "RETIREMENT" && (
          <NumField
            label="Retire at age"
            value={goal.retire_age ?? NaN}
            onChange={(v) => set({ retire_age: Math.round(v) })}
            step="1"
            min={40}
            max={90}
            suffix="yrs"
            field={`${p}.retire_age`}
            error={err(`${p}.retire_age`)}
            hint={yrs !== null && yrs > 0 ? `${yrs} years from now` : undefined}
          />
        )}
        <SelectField
          label="Its cost rises with"
          value={goal.inflation}
          onChange={(v) => set({ inflation: v as Inflation })}
          options={INFLATION_OPTIONS}
          help={
            <HelpTip label="cost inflation">
              Education, healthcare and housing prices move differently from general prices from year to year. In the official CPI their averages were close to general inflation (about 5% a year, FY2013 to FY2025).
            </HelpTip>
          }
        />
      </div>
      <div className="grid gap-4 rounded-xl bg-slate-50/80 p-3.5 sm:grid-cols-2">
        <div className="text-sm">
          <label htmlFor={sliderId} className="font-medium text-slate-800">
            Importance: <span className="font-semibold text-blue-700">{priorityWord(goal.priority)} ({goal.priority})</span>
          </label>
          <HelpTip label="priority">
            When money is short, higher-priority goals are protected first and lower-priority ones give way.
          </HelpTip>
          <input
            id={sliderId}
            type="range"
            min={0.5}
            max={5}
            step={0.5}
            value={goal.priority}
            aria-valuetext={`${priorityWord(goal.priority)} (${goal.priority})`}
            onChange={(e) => set({ priority: parseFloat(e.target.value) })}
            className={`mt-2.5 block w-full ${focusRing}`}
          />
          <div className="mt-1 flex justify-between text-[11px] text-slate-500" aria-hidden>
            <span>Nice to have</span>
            <span>Critical</span>
          </div>
        </div>
        <label className="flex items-start gap-2.5 text-sm text-slate-800">
          <input
            type="checkbox"
            checked={!!goal.high_priority}
            onChange={(e) => set({ high_priority: e.target.checked })}
            className={`mt-0.5 size-4 rounded accent-blue-600 ${focusRing}`}
          />
          <span>
            <span className="font-medium">Protect this goal in bad markets</span>
            <HelpTip label="protecting a goal">
              Adds a hard limit on how far this goal may fall short in the worst tenth of simulated futures (a CVaR limit). It can lower expected returns to keep this goal safe. If the cost is due this year (0 years), the plan aims to pay it in full. Use it for essentials.
            </HelpTip>
            <span className="mt-0.5 block text-xs text-slate-500">Recommended for essentials like education or medical emergencies.</span>
          </span>
        </label>
      </div>
      <div className="flex justify-end">
        <Button variant="danger" className="!px-3 !py-1.5 !text-xs" onClick={onRemove} disabled={!canRemove}>
          Remove this goal
        </Button>
      </div>
    </div>
  );
}

function GoalsStep({
  value,
  onChange,
  defaults,
  err,
  open,
  setOpen,
}: {
  value: PlanRequest;
  onChange: (r: PlanRequest) => void;
  defaults: Defaults;
  err: Err;
  open: number | null;
  setOpen: (i: number | null) => void;
}) {
  const age = value.household.age;
  const full = value.goals.length >= defaults.limits.max_goals;
  const set = (goals: GoalIn[]) => onChange({ ...value, goals });
  return (
    <Card
      className="animate-fade-up"
      title="Your goals"
      subtitle={`Add up to ${defaults.limits.max_goals} goals. Click any goal card to configure its timing, inflation and priority.`}
      action={
        <Button
          variant="ghost"
          className="!px-3 !py-1.5 !text-xs"
          onClick={() => {
            onChange({ household: defaults.household, goals: defaults.goals, settings: defaults.settings });
            setOpen(null);
          }}
        >
          Reset to example
        </Button>
      }
    >
      <ul className="space-y-2.5">
        {value.goals.map((g, i) => {
          const p = `goals.${i}`;
          const bad = ["name", "target", "year", "annual_prob", "retire_age", "max_postpone"].some((f) => err(`${p}.${f}`));
          const isOpen = open === i;
          const panel = `goal-panel-${i}`;
          return (
            <li
              key={i}
              className={`rounded-xl border transition-all ${
                bad
                  ? "border-red-300 bg-red-50/30"
                  : isOpen
                    ? "border-blue-300 bg-white shadow-sm ring-1 ring-blue-100"
                    : "border-slate-200 bg-slate-50/50 hover:border-slate-300 hover:bg-white"
              }`}
            >
              <button
                type="button"
                aria-expanded={isOpen}
                aria-controls={panel}
                onClick={() => setOpen(isOpen ? null : i)}
                className={`flex w-full items-center gap-3 rounded-xl px-4 py-3.5 text-left ${focusRing}`}
              >
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="truncate font-semibold text-slate-900">{g.name || "Untitled goal"}</span>
                    <Chip tone={TYPE_TONE[g.type]}>{TYPE_LABEL[g.type]}</Chip>
                    {g.high_priority && <Chip tone="slate">Protected</Chip>}
                    {bad && <Chip tone="red">Needs attention</Chip>}
                  </span>
                  <span className="mt-1 block text-xs text-slate-600 sm:text-sm">
                    <strong className="font-semibold text-slate-800">
                      {Number.isFinite(g.target) && g.target > 0 ? inr(g.target) : "no amount"}
                    </strong>
                    {g.type === "RETIREMENT" ? " /yr" : ""} · {whenText(g, age)} · {priorityWord(g.priority)} ·{" "}
                    <span className="capitalize">{g.inflation}</span> CPI
                  </span>
                </span>
                <span aria-hidden className={`text-sm text-slate-400 transition-transform ${isOpen ? "rotate-180 text-blue-600" : ""}`}>
                  ▾
                </span>
              </button>
              {isOpen && (
                <div id={panel} className="px-4 pb-4">
                  <GoalEditor
                    goal={g}
                    age={age}
                    err={err}
                    p={p}
                    canRemove={value.goals.length > 1}
                    onChange={(ng) => set(value.goals.map((x, j) => (j === i ? ng : x)))}
                    onRemove={() => {
                      set(value.goals.filter((_, j) => j !== i));
                      setOpen(null);
                    }}
                  />
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {err("goals") && <p className="mt-2 text-sm font-medium text-red-700">{err("goals")}</p>}
      <div className="mt-5 border-t border-slate-100 pt-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Quick-add a goal template</h3>
        <div className="mt-2.5 flex flex-wrap gap-2">
          {TEMPLATES.map((t) => (
            <button
              key={t.id}
              type="button"
              disabled={full}
              onClick={() => {
                const g = fromTemplate(t, value.goals, age);
                set([...value.goals, g]);
                setOpen(value.goals.length);
              }}
              className={`rounded-full border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-700 shadow-2xs transition-colors hover:border-blue-400 hover:bg-blue-50/60 hover:text-blue-800 disabled:opacity-50 ${focusRing}`}
            >
              + {t.label}
            </button>
          ))}
        </div>
        {full && <p className="mt-2 text-xs text-slate-500">You have reached the limit of {defaults.limits.max_goals} goals.</p>}
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------ step 3
function ReviewStep({ value, onChange, defaults, err }: { value: PlanRequest; onChange: (r: PlanRequest) => void; defaults: Defaults; err: Err }) {
  const st = value.settings;
  const hh = value.household;
  const [branchText, setBranchText] = useState(st.branching.join(", "));
  const set = (patch: Partial<typeof st>) => onChange({ ...value, settings: { ...st, ...patch } });
  const ok = st.branching.every((b) => Number.isInteger(b) && b >= 2);
  const leaves = st.branching.reduce((a, b) => a * b, 1);
  const wealth = hh.initial_wealth.equity + hh.initial_wealth.debt + hh.initial_wealth.gold;

  return (
    <div className="space-y-5 animate-fade-up">
      <Card title="Review your inputs" subtitle="Everything below will be passed to the stochastic solver.">
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-xl bg-slate-50 p-3.5">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Household</div>
            <div className="mt-1 text-sm font-semibold text-slate-900">Age {hh.age} · {inr(hh.surplus)}/yr</div>
            <div className="text-xs text-slate-600">+{(hh.step_up * 100).toFixed(1).replace(/\.0$/, "")}% step-up each year</div>
          </div>
          <div className="rounded-xl bg-slate-50 p-3.5">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Existing Wealth</div>
            <div className="mt-1 text-sm font-semibold text-slate-900">{inr(wealth)}</div>
            <div className="text-xs text-slate-600">
              {wealth > 0
                ? `${pct(hh.initial_wealth.equity / wealth)} Eq · ${pct(hh.initial_wealth.debt / wealth)} Debt · ${pct(hh.initial_wealth.gold / wealth)} Gold`
                : "Starting fresh"}
            </div>
          </div>
          <div className="rounded-xl bg-slate-50 p-3.5">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Scenario Tree</div>
            <div className="mt-1 text-sm font-semibold text-slate-900">{leaves} simulated futures</div>
            <div className="text-xs text-slate-600">
              {st.return_view === "historical" ? "Historical sample" : st.return_view === "longrun" ? "Long-run view" : "Blended returns"}
            </div>
          </div>
        </div>
        <div className="mt-4">
          <Table caption="Goals">
            <thead>
              <tr>
                <Th>Goal</Th>
                <Th>Type</Th>
                <Th align="right">Amount</Th>
                <Th>When</Th>
                <Th>Importance</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {value.goals.map((g, i) => (
                <tr key={i} className="hover:bg-slate-50/70">
                  <Td strong>{g.name}</Td>
                  <Td>
                    <Chip tone={TYPE_TONE[g.type]}>{TYPE_LABEL[g.type]}</Chip>
                  </Td>
                  <Td align="right">
                    {inr(g.target)}
                    {g.type === "RETIREMENT" ? " /yr" : ""}
                  </Td>
                  <Td>{whenText(g, hh.age)}</Td>
                  <Td>
                    {priorityWord(g.priority)}
                    {g.high_priority ? " · Protected" : ""}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      </Card>

      <details
        className="rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs"
        open={!!(err("settings.branching") || err("settings.time_limit") || err("settings.alpha") || err("settings.default_cvar_limit") || err("settings.equity_cap"))}
      >
        <summary className={`cursor-pointer text-base font-semibold text-slate-900 ${focusRing}`}>
          Advanced model &amp; solver settings{" "}
          <span className="text-sm font-normal text-slate-500">(optional — defaults are calibrated for stability)</span>
        </summary>
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div className="text-sm">
            <label htmlFor="branching" className="font-medium text-slate-800">
              Scenarios per year
            </label>
            <HelpTip label="scenario branching">
              The planner simulates a tree of possible futures. Each number is how many ways the market can move in that year, so 6, 5, 4 gives 120 futures over 3 years. More futures give a steadier answer but take longer; with fewer than about 100 the suggested split can change noticeably from run to run.
            </HelpTip>
            <input
              id="branching"
              value={branchText}
              aria-invalid={!!err("settings.branching")}
              aria-describedby="branching-msg"
              onChange={(e) => {
                setBranchText(e.target.value);
                const b = e.target.value.split(/[ ,]+/).filter(Boolean).map(Number);
                set({ branching: b.length && b.every((x) => Number.isFinite(x)) ? b : [] });
              }}
              className={`mt-1.5 w-full rounded-lg border bg-white px-3 py-2 text-sm tabular-nums shadow-xs ${
                err("settings.branching") ? "border-red-500" : "border-slate-300"
              } ${focusRing}`}
            />
            <p id="branching-msg" className={`mt-1 text-xs ${err("settings.branching") ? "font-medium text-red-700" : "text-slate-500"}`}>
              {err("settings.branching") ?? (ok ? `${leaves} futures over ${st.branching.length} year${st.branching.length === 1 ? "" : "s"} (limit ${defaults.limits.max_leaves})` : "")}
            </p>
          </div>
          <NumField
            label="Worst-case level (alpha)"
            value={st.alpha}
            onChange={(v) => set({ alpha: v })}
            min={0.5}
            max={0.99}
            step="0.01"
            field="settings.alpha"
            error={err("settings.alpha")}
            hint="0.90 = worst 10% of futures"
            help={<HelpTip label="worst-case level">Risk limits look at the average outcome in the worst (1 − level) share of futures. 0.90 → worst 10%.</HelpTip>}
          />
          <NumField
            label="Allowed shortfall when protected"
            value={st.default_cvar_limit}
            onChange={(v) => set({ default_cvar_limit: v })}
            min={0}
            max={1}
            step="0.05"
            field="settings.default_cvar_limit"
            error={err("settings.default_cvar_limit")}
            hint="0 = never short, 1 = no limit"
            help={<HelpTip label="allowed shortfall">For protected goals: the largest average shortfall (as a share of the goal) allowed in the worst-case futures. A protected fixed-date goal due this year is always planned with 0.</HelpTip>}
          />
          <NumField
            label="Max equity in any goal"
            value={st.equity_cap}
            onChange={(v) => set({ equity_cap: v })}
            scale={100}
            suffix="%"
            step="5"
            min={0.1}
            max={1}
            field="settings.equity_cap"
            error={err("settings.equity_cap")}
          />
          <NumField
            label="Solver time limit"
            value={st.time_limit}
            onChange={(v) => set({ time_limit: v })}
            min={5}
            max={defaults.limits.max_time_limit}
            step="5"
            suffix="sec"
            field="settings.time_limit"
            error={err("settings.time_limit")}
          />
          <NumField label="Random seed" value={st.seed} onChange={(v) => set({ seed: Math.round(v) })} step="1" min={0} hint="same seed → same scenarios" />
          <SelectField
            label="Return assumptions"
            value={st.return_view ?? "blended"}
            onChange={(v) => set({ return_view: v === "historical" || v === "longrun" ? v : "blended" })}
            options={[
              { value: "blended", label: "Blended: half history, half long-run view" },
              { value: "longrun", label: "Long-run view only (equity 11%, debt 7%, gold 7%)" },
              { value: "historical", label: "Historical sample as it is" },
            ]}
            help={
              <HelpTip label="return assumptions">
                In the historical sample gold returned as much as equity with less risk, so a plan built on it leans heavily on gold. Blended (the default) moves each asset&apos;s average return halfway towards a long-run assumption (equity 11%, debt 7%, gold 7% a year); the long-run setting goes all the way.
              </HelpTip>
            }
          />
          <SelectField
            label="Stability check"
            value={String(st.stability_seeds ?? 0)}
            onChange={(v) => set({ stability_seeds: Number(v) })}
            options={[
              { value: "0", label: "Off" },
              { value: "2", label: "Re-solve 2 more times" },
              { value: "3", label: "Re-solve 3 more times" },
              { value: "4", label: "Re-solve 4 more times" },
            ]}
            help={<HelpTip label="stability check">Solves the same plan again on differently drawn futures and shows how much today&apos;s suggested split moves.</HelpTip>}
          />
        </div>
        <div className="mt-4 space-y-2.5 border-t border-slate-100 pt-4 text-sm text-slate-800">
          <label className="flex items-start gap-2.5">
            <input
              type="checkbox"
              checked={st.binary_postponement}
              onChange={(e) => set({ binary_postponement: e.target.checked })}
              className={`mt-0.5 size-4 rounded accent-blue-600 ${focusRing}`}
            />
            <span>
              Postponing a flexible goal is all-or-nothing{" "}
              <span className="text-slate-500">(exact MIP solve; untick to allow paying in instalments)</span>
            </span>
          </label>
          <label className="flex items-start gap-2.5">
            <input
              type="checkbox"
              checked={st.compute_vss}
              onChange={(e) => set({ compute_vss: e.target.checked })}
              className={`mt-0.5 size-4 rounded accent-blue-600 ${focusRing}`}
            />
            <span>
              Also measure the value of planning for uncertainty{" "}
              <span className="text-slate-500">(VSS — takes about 3× the run time)</span>
            </span>
          </label>
        </div>
      </details>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ wizard
export default function PlanWizard({
  defaults,
  value,
  onChange,
  step,
  onStep,
  issues,
  shown,
  visited,
  open,
  setOpen,
  onRun,
  running,
}: {
  defaults: Defaults;
  value: PlanRequest;
  onChange: (r: PlanRequest) => void;
  step: Step;
  onStep: (s: Step) => void;
  issues: Issue[];
  shown: boolean[];
  visited: boolean[];
  open: number | null;
  setOpen: (i: number | null) => void;
  onRun?: () => void;
  running?: boolean;
}) {
  const byField = new Map<string, string>();
  for (const i of issues) if (!byField.has(i.field)) byField.set(i.field, i.message);
  const goalCount = value.goals.length;
  const [touchedState, setTouchedState] = useState<{ count: number; set: Set<string> }>({ count: goalCount, set: new Set() });
  let touched = touchedState.set;
  if (touchedState.count !== goalCount) {
    touched = new Set([...touched].filter((f) => !f.startsWith("goals.")));
    setTouchedState({ count: goalCount, set: touched });
  }
  const err: Err = (field) => (shown[step] || touched.has(field) ? byField.get(field) : undefined);

  return (
    <div
      className="space-y-4"
      onBlur={(e) => {
        const f = (e.target as HTMLElement).dataset?.field;
        if (f && !touched.has(f)) setTouchedState({ count: goalCount, set: new Set(touched).add(f) });
      }}
    >
      <StepBar step={step} onStep={onStep} issues={issues} shown={shown} visited={visited} />
      {step === 0 && <HouseholdStep value={value} onChange={onChange} err={err} />}
      {step === 1 && <GoalsStep value={value} onChange={onChange} defaults={defaults} err={err} open={open} setOpen={setOpen} />}
      {step === 2 && <ReviewStep value={value} onChange={onChange} defaults={defaults} err={err} />}
      <div className="flex items-center justify-between pt-1">
        <Button variant="ghost" onClick={() => onStep(Math.max(0, step - 1) as Step)} disabled={step === 0}>
          ← Back
        </Button>
        {step < 2 ? (
          <Button variant="secondary" onClick={() => onStep((step + 1) as Step)}>
            Next: {STEPS[step + 1].title} →
          </Button>
        ) : (
          onRun && (
            <Button variant="primary" onClick={onRun} disabled={running}>
              {running ? "Optimising…" : "Optimise my plan →"}
            </Button>
          )
        )}
      </div>
    </div>
  );
}
