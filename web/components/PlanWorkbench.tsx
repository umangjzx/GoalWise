"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { cancelPlan, getDefaults } from "@/lib/api";
import { expectedSeconds, rangeText } from "@/lib/eta";
import { applyHandoff, consumeHandoff } from "@/lib/flow";
import { FALLBACK_DEFAULTS, HOUSEHOLD_PRESETS } from "@/lib/presets";
import { sanitise } from "@/lib/restore";
import { solveRequest } from "@/lib/run";
import { readShared } from "@/lib/saved";
import type { Defaults, IntakeDraft, Job, PlanRequest, PlanResult, SettingsIn } from "@/lib/types";
import { toRequest, validate, type Step } from "@/lib/validate";
import { ArrowRightIcon, BoltIcon, CalculatorIcon, SparklesIcon } from "./Icons";
import DescribeBox from "./DescribeBox";
import PlanResults from "./PlanResults";
import PlanWizard from "./PlanWizard";
import SavedPlans from "./SavedPlans";
import SummaryPanel from "./SummaryPanel";
import WhichTool from "./WhichTool";
import { Button, Card, Chip, Notice } from "./ui";

const STORAGE_KEY = "goalwise.plan.v2";
const PHASES = ["Building scenarios from historical data", "Optimising your plan", "Preparing results"];
const phaseIndex = (phase: string | null | undefined) =>
  !phase ? 0 : phase.startsWith("Building") ? 0 : phase.startsWith("Optimising") ? 1 : 2;

function restore(d: Defaults): PlanRequest | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    return raw ? sanitise(JSON.parse(raw), d) : null;
  } catch {
    return null;
  }
}

export default function PlanWorkbench() {
  const [defaults, setDefaults] = useState<Defaults | null>(null);
  const [req, setReq] = useState<PlanRequest | null>(null);
  const [apiOffline, setApiOffline] = useState<string | null>(null);
  const [restored, setRestored] = useState(false);
  const [handoffBanner, setHandoffBanner] = useState<{ message: string; prev: PlanRequest; title?: string } | null>(null);
  const [activePreset, setActivePreset] = useState<string | null>(null);
  const [step, setStep] = useState<Step>(0);
  const [shown, setShown] = useState([false, false, false]);
  const [visited, setVisited] = useState([true, false, false]);
  const [open, setOpen] = useState<number | null>(null);
  const [view, setView] = useState<"edit" | "running" | "results">("edit");
  const [job, setJob] = useState<Job | null>(null);
  const [result, setResult] = useState<{ data: PlanResult; request: PlanRequest; id: string } | null>(null);
  const [sharedNote, setSharedNote] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const runId = useRef(0);
  const busy = useRef(false);
  const jobRef = useRef<string | null>(null);
  const topRef = useRef<HTMLDivElement>(null);
  const wizardRef = useRef<HTMLDivElement>(null);

  const sharedHash = useRef<string | null>(null);
  const load = useCallback(() => {
    if (sharedHash.current === null) sharedHash.current = window.location.hash;

    const hydrate = (d: Defaults) => {
      setDefaults(d);
      const example: PlanRequest = { household: d.household, goals: d.goals, settings: d.settings };
      const shared = readShared(sharedHash.current ?? "", d);
      let initial = example;
      if (shared) {
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
        initial = shared;
        setSharedNote(true);
      } else {
        const saved = restore(d);
        if (saved) {
          initial = saved;
          setRestored(JSON.stringify(saved) !== JSON.stringify(example));
        }
      }

      const handoff = consumeHandoff();
      if (handoff) {
        const applied = applyHandoff(initial, handoff, d.limits.max_goals);
        setHandoffBanner({ message: applied.message, prev: initial });
        setReq(applied.next);
        setStep(applied.step);
        setVisited((v) => v.map((x, i) => x || i === applied.step));
        if (applied.openGoalIndex !== null) setOpen(applied.openGoalIndex);
        setRestored(false);
        if (window.location.search.includes("handoff=")) {
          window.history.replaceState(null, "", window.location.pathname);
        }
        return;
      }
      setReq(initial);
    };

    getDefaults()
      .then((d) => {
        setApiOffline(null);
        hydrate(d);
      })
      .catch((e: Error) => {
        setApiOffline(e.message);
        hydrate(FALLBACK_DEFAULTS);
      });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!req) return;
    const t = setTimeout(() => window.localStorage.setItem(STORAGE_KEY, JSON.stringify(req)), 400);
    return () => clearTimeout(t);
  }, [req]);

  const issues = useMemo(() => (defaults && req ? validate(req, defaults.limits) : []), [defaults, req]);

  const goTo = useCallback(
    (s: Step) => {
      setShown((sh) => sh.map((v, i) => v || i === step) as boolean[]);
      setVisited((v) => v.map((x, i) => x || i === s));
      setStep(s);
      topRef.current?.scrollIntoView({ block: "start" });
    },
    [step],
  );

  const run = useCallback(
    async (override?: PlanRequest) => {
      const source = override ?? req;
      if (!source || !defaults || busy.current) return;
      setError(null);
      const problems = override ? validate(override, defaults.limits) : issues;
      if (problems.length > 0) {
        setShown([true, true, true]);
        goTo(problems[0].step);
        setView("edit");
        return;
      }
      busy.current = true;
      const id = ++runId.current;
      const sent = toRequest(source);
      setJob(null);
      setView("running");
      topRef.current?.scrollIntoView({ block: "start" });
      try {
        const out = await solveRequest(sent, {
          stopped: () => runId.current !== id,
          onId: (jid) => {
            jobRef.current = jid;
          },
          onJob: (j) => setJob(j),
        });
        if (runId.current !== id) return;
        if (!out) {
          setView("edit");
          return;
        }
        setApiOffline(null);
        setResult({ data: out.result, request: sent, id: out.id });
        setView("results");
        topRef.current?.scrollIntoView({ block: "start" });
      } catch (e) {
        if (runId.current !== id) return;
        setError((e as Error).message);
        setView("edit");
      } finally {
        if (runId.current === id) {
          busy.current = false;
          jobRef.current = null;
        }
      }
    },
    [req, defaults, issues, goTo],
  );

  const rerun = (patch: Partial<SettingsIn>) => {
    if (!result) return;
    const next = { ...result.request, settings: { ...result.request.settings, ...patch } };
    setReq((r) => (r ? { ...r, settings: { ...r.settings, ...patch } } : r));
    void run(next);
  };

  const applyFix = (next: PlanRequest, label: string) => {
    if (!result) return;
    setHandoffBanner({ message: `Applied “${label}”. Undo restores your earlier inputs.`, prev: req ?? result.request, title: "Change applied from the fix list" });
    setReq(next);
    void run(next);
  };

  const cancel = () => {
    runId.current++;
    busy.current = false;
    if (jobRef.current) void cancelPlan(jobRef.current);
    jobRef.current = null;
    setView("edit");
  };

  /** Load a draft read from the person's own words. Only the fields it found replace the form; everything else about the household is reset, not carried over. */
  const useDraft = (d: IntakeDraft) => {
    if (!req) return;
    const h = d.household;
    setReq({
      household: {
        age: h.age ?? req.household.age,
        surplus: h.surplus ?? req.household.surplus,
        step_up: h.step_up ?? 0.05,
        initial_wealth: h.initial_wealth ?? { equity: 0, debt: 0, gold: 0 },
      },
      goals: d.goals.length > 0 ? d.goals : req.goals,
      settings: req.settings,
    });
    setActivePreset(null);
    setRestored(false);
    setSharedNote(false);
    setHandoffBanner(null);
    setOpen(null);
    setStep(0);
  };

  const applyPreset = (id: string) => {
    if (!defaults) return;
    const p = HOUSEHOLD_PRESETS.find((x) => x.id === id);
    if (!p) return;
    setReq({
      household: p.household,
      goals: p.goals,
      settings: { ...defaults.settings, ...(p.settings ?? {}) },
    });
    setActivePreset(id);
    setRestored(false);
    setSharedNote(false);
    setHandoffBanner(null);
    setOpen(null);
  };

  if (!defaults || !req) {
    return (
      <div role="status" className="space-y-4 py-10">
        <div className="h-32 animate-pulse rounded-2xl bg-slate-200/70" />
        <div className="grid gap-6 lg:grid-cols-[1fr_24rem]">
          <div className="h-96 animate-pulse rounded-2xl bg-slate-200/60" />
          <div className="h-80 animate-pulse rounded-2xl bg-slate-200/60" />
        </div>
      </div>
    );
  }

  const running = view === "running";
  const phaseIdx = phaseIndex(job?.phase);

  return (
    <div ref={topRef} className="scroll-mt-4 space-y-6">
      {view === "results" && result ? (
        <PlanResults
          result={result.data}
          request={result.request}
          jobId={result.id}
          onEdit={() => setView("edit")}
          onRerun={rerun}
          onApply={applyFix}
          assistant={!!defaults?.assistant?.enabled}
        />
      ) : (
        <>
          {/* Hero Header */}
          <section className="relative overflow-hidden rounded-2xl border border-slate-200/90 bg-gradient-to-br from-slate-900 via-slate-900 to-blue-950 p-6 text-white shadow-sm sm:p-8">
            <div className="relative z-10 flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
              <div className="max-w-2xl">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-blue-200 ring-1 ring-white/15">
                    <SparklesIcon className="size-3.5" />
                    Multi-goal planner
                  </span>
                </div>
                <h1 className="mt-3 text-2xl font-bold tracking-tight text-white sm:text-3xl">
                  Plan every household goal together
                </h1>
                <p className="mt-2 text-sm leading-relaxed text-slate-300 sm:text-base">
                  Instead of isolated SIP calculators, goalwise optimises your asset mix, tax-aware rebalancing, and goal priorities
                  jointly across simulated Indian market and inflation futures — protecting your critical goals first.
                </p>
              </div>
              <div className="flex flex-wrap gap-2.5 lg:flex-col lg:items-end">
                <Link
                  href="/tools"
                  className="inline-flex items-center gap-2 rounded-xl bg-white/10 px-4 py-2.5 text-sm font-semibold text-white ring-1 ring-white/20 transition hover:bg-white/20"
                >
                  <CalculatorIcon className="size-4 text-blue-300" />
                  Financial Toolkit
                  <ArrowRightIcon className="size-3.5 opacity-70" />
                </Link>
                <Link
                  href="/quick"
                  className="inline-flex items-center gap-2 rounded-xl bg-blue-600/90 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-blue-500"
                >
                  <BoltIcon className="size-4" />
                  Quick Check &amp; MF Lookback
                </Link>
              </div>
            </div>
          </section>

          <WhichTool where="plan" />

          {handoffBanner && view === "edit" && (
            <Notice
              kind="success"
              title={handoffBanner.title ?? "Imported from tool into your plan"}
              action={
                <div className="flex gap-1.5">
                  <Button
                    variant="secondary"
                    className="!px-3 !py-1.5 !text-xs"
                    onClick={() => {
                      setReq(handoffBanner.prev);
                      setHandoffBanner(null);
                    }}
                  >
                    Undo
                  </Button>
                  <Button variant="ghost" className="!px-2.5 !py-1.5 !text-xs" onClick={() => setHandoffBanner(null)}>
                    Dismiss
                  </Button>
                </div>
              }
            >
              {handoffBanner.message}
            </Notice>
          )}

          {apiOffline && (
            <Notice
              kind="warn"
              title="Planning API is offline — editing in local preview mode"
              action={
                <Button variant="secondary" className="!px-3 !py-1.5 !text-xs" onClick={load}>
                  Reconnect
                </Button>
              }
            >
              You can configure your household, import items from the{" "}
              <Link href="/tools" className="font-semibold underline underline-offset-2">
                Financial Toolkit
              </Link>
              , and save/share plans. To run the stochastic solver, start FastAPI:{" "}
              <code className="rounded bg-amber-100 px-1.5 py-0.5 text-xs">python -m uvicorn src.api.main:app --port 8000</code>
            </Notice>
          )}

          {result && view === "edit" && (
            <Notice
              kind="info"
              action={
                <Button variant="secondary" className="!px-3 !py-1.5 !text-xs" onClick={() => setView("results")}>
                  View last results
                </Button>
              }
            >
              You have a solved plan from your last run ready to inspect.
            </Notice>
          )}
          {sharedNote && view === "edit" && (
            <Notice
              kind="info"
              action={
                <Button variant="ghost" className="!px-2.5 !py-1 !text-xs" onClick={() => setSharedNote(false)}>
                  Dismiss
                </Button>
              }
            >
              Loaded inputs from a shared link. Save them locally or run the optimiser when ready.
            </Notice>
          )}
          {restored && view === "edit" && !handoffBanner && (
            <Notice
              kind="info"
              action={
                <Button
                  variant="ghost"
                  className="!px-2.5 !py-1 !text-xs"
                  onClick={() => {
                    setReq({ household: defaults.household, goals: defaults.goals, settings: defaults.settings });
                    setRestored(false);
                    setActivePreset("example");
                    setOpen(null);
                  }}
                >
                  Reset to example
                </Button>
              }
            >
              Restored your previous session inputs automatically.
            </Notice>
          )}
          {defaults.life_table_placeholder && (
            <Notice kind="warn">
              The life table behind the retirement estimate is a synthetic placeholder, so retirement figures are illustrative only.
            </Notice>
          )}
          {error && (
            <Notice
              kind="error"
              title="The plan could not be solved"
              action={
                <Link href="/tools" className="rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-50">
                  Use offline Toolkit →
                </Link>
              }
            >
              {error}
            </Notice>
          )}

          {running ? (
            <Card>
              <div role="status" aria-live="polite" className="py-8 text-center">
                <div className="mx-auto h-2 w-full max-w-md overflow-hidden rounded-full bg-slate-100">
                  <div className="h-full w-1/3 animate-[slide_1.2s_ease-in-out_infinite] rounded-full bg-blue-600" />
                </div>
                <p className="mt-5 text-xl font-bold tracking-tight text-slate-900">{job?.phase ?? "Starting solver"}…</p>
                <p className="mt-1 text-sm text-slate-600 tabular-nums">
                  {job?.status === "queued" ? `${job.queue_position} plan${job.queue_position === 1 ? "" : "s"} ahead of yours · ` : ""}
                  {(job?.elapsed ?? 0).toFixed(0)}s elapsed
                </p>
                <ol className="mx-auto mt-6 inline-block space-y-2 rounded-xl border border-slate-100 bg-slate-50 px-6 py-4 text-left text-sm">
                  {PHASES.map((p, i) => (
                    <li
                      key={p}
                      className={`flex items-center gap-2.5 ${
                        i < phaseIdx ? "text-emerald-700" : i === phaseIdx ? "font-semibold text-slate-900" : "text-slate-400"
                      }`}
                    >
                      <span aria-hidden className="inline-block w-4 text-center">
                        {i < phaseIdx ? "✓" : i === phaseIdx ? "●" : "○"}
                      </span>
                      {p}
                    </li>
                  ))}
                </ol>
                {req && (
                  <p className="mt-4 text-xs text-slate-500">
                    Solver time limit: {req.settings.time_limit}s per solve
                    {req.settings.stability_seeds ? ` · solving ${req.settings.stability_seeds + 1}× for stability check` : ""}.
                  </p>
                )}
                {req && (
                  <p className="mt-1.5 text-xs text-slate-500">
                    Plans like this usually take {rangeText(expectedSeconds(req.settings.branching, 1 + (req.settings.stability_seeds ?? 0) + (req.settings.compute_vss ? 2 : 0)))}.
                    The first one after the server starts can take a few seconds longer while it loads data.
                  </p>
                )}
                <div className="mt-5">
                  <Button variant="secondary" onClick={cancel}>
                    Cancel and return to editor
                  </Button>
                </div>
              </div>
            </Card>
          ) : (
            <div ref={wizardRef} className="scroll-mt-20 space-y-5">
              {defaults?.assistant?.enabled && <DescribeBox model={defaults.assistant.model} onUse={useDraft} />}

              {/* Household Archetype Presets */}
              <div className="rounded-2xl border border-slate-200/90 bg-white p-4 shadow-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Load a sample Indian household
                  </h2>
                  <Chip tone="slate">1-click presets</Chip>
                </div>
                <div className="mt-2.5 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  {HOUSEHOLD_PRESETS.map((p) => {
                    const active = activePreset === p.id;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => applyPreset(p.id)}
                        className={`rounded-xl border p-3 text-left transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                          active
                            ? "border-blue-500 bg-blue-50/70 ring-1 ring-blue-200"
                            : "border-slate-200 bg-slate-50/50 hover:border-slate-300 hover:bg-white"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="text-sm font-semibold text-slate-900">{p.title}</span>
                          <span className="text-[11px] font-medium text-blue-700">{p.tag}</span>
                        </div>
                        <p className="mt-1 text-xs leading-snug text-slate-600">{p.summary}</p>
                      </button>
                    );
                  })}
                </div>
              </div>

              <SavedPlans
                req={req}
                onLoad={(r) => {
                  setReq(sanitise(r, defaults) ?? r);
                  setActivePreset(null);
                  setRestored(false);
                  setSharedNote(false);
                  setHandoffBanner(null);
                  setOpen(null);
                  setStep(0);
                }}
              />

              <div className="grid grid-cols-1 items-start gap-6 pb-24 lg:grid-cols-[minmax(0,1fr)_24rem] lg:pb-0">
                <PlanWizard
                  defaults={defaults}
                  value={req}
                  onChange={(next) => {
                    setActivePreset(null);
                    setReq(next);
                  }}
                  step={step}
                  onStep={goTo}
                  issues={issues}
                  shown={shown}
                  visited={visited}
                  open={open}
                  setOpen={setOpen}
                  onRun={() => void run()}
                  running={running}
                />
                <div className="lg:sticky lg:top-20">
                  <SummaryPanel
                    req={req}
                    issues={issues}
                    showIssues={shown.some(Boolean)}
                    onGoTo={goTo}
                    onRun={() => void run()}
                    running={running}
                    apiOffline={!!apiOffline}
                    onSelectGoal={(idx) => setOpen(idx)}
                  />
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {view === "edit" && (
        <div className="fixed inset-x-0 bottom-0 z-20 border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur-md lg:hidden">
          <div className="mx-auto flex max-w-7xl items-center gap-3">
            <span className="flex-1 text-sm font-medium text-slate-700">
              {issues.length === 0 ? "Ready to optimise your plan" : `${issues.length} item${issues.length === 1 ? "" : "s"} to fix`}
            </span>
            <Button variant="primary" onClick={() => void run()}>
              Optimise plan
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
