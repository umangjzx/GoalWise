/**
 * How long a plan usually takes, so the page can say so before the person waits.
 * One solve on an ordinary laptop took about 2 s with 27 futures, 3 s with 36, 8 s with 60 and 10-14 s with 120 (6 x 5 x 4);
 * the ranges leave room for a busy machine, because the same solve ran about twice as slow while other programs were working.
 */
export function solveSeconds(branching: number[]): [number, number] {
  const leaves = branching.reduce((a, b) => a * b, 1);
  if (leaves <= 30) return [2, 6];
  if (leaves <= 40) return [3, 8];
  if (leaves <= 70) return [6, 15];
  if (leaves <= 130) return [10, 25];
  return [15, 40];
}

/** Range for `solves` solves one after another, or spread over `workers` solvers running at the same time. */
export function expectedSeconds(branching: number[], solves = 1, workers = 1): [number, number] {
  const rounds = Math.ceil(solves / Math.max(1, workers));
  const [lo, hi] = solveSeconds(branching);
  return [lo * rounds, hi * rounds];
}

export function rangeText([lo, hi]: [number, number]): string {
  if (hi <= 90) return `${lo}–${hi} seconds`;
  const m = (s: number) => Math.max(1, Math.round(s / 60));
  return m(lo) === m(hi) ? `about ${m(lo)} minute${m(lo) === 1 ? "" : "s"}` : `${m(lo)}–${m(hi)} minutes`;
}
