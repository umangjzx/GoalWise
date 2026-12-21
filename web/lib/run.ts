import { cancelPlan, createPlan, getPlan } from "./api";
import type { Job, PlanRequest, PlanResult } from "./types";

export interface RunHooks {
  /** Called with every poll result, for progress display. */
  onJob?: (j: Job) => void;
  /** Called once the server has accepted the plan. */
  onId?: (id: string) => void;
  /** Return true to stop waiting (the caller cancelled or moved on). */
  stopped: () => boolean;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * Submit a plan and wait for it. Returns null when the caller stopped waiting (the plan is cancelled on the server).
 * A few failed polls in a row are tolerated, because the plan keeps solving while the connection hiccups.
 */
export async function solveRequest(sent: PlanRequest, hooks: RunHooks): Promise<{ id: string; result: PlanResult } | null> {
  const { id } = await createPlan(sent);
  if (hooks.stopped()) {
    void cancelPlan(id);
    return null;
  }
  hooks.onId?.(id);
  let failures = 0;
  for (;;) {
    let j: Job;
    try {
      j = await getPlan(id);
      failures = 0;
    } catch (e) {
      if ((e as { status?: number }).status === 404 || ++failures >= 5) throw e;
      await sleep(1500);
      if (hooks.stopped()) return null;
      continue;
    }
    if (hooks.stopped()) return null;
    hooks.onJob?.(j);
    if (j.status === "done" && j.result) return { id, result: j.result };
    if (j.status === "error") throw new Error(j.error ?? "The optimiser failed.");
    if (j.status === "cancelled") return null;
    await sleep(800);
  }
}
