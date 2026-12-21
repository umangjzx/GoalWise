"use client";

import { useEffect, useState } from "react";
import { aiExplain } from "@/lib/api";
import type { Explanation } from "@/lib/types";
import { Button, Card, Chip, Notice } from "./ui";

/**
 * "Explain this in plain words". The facts are written from the stored result by code. When an assistant is switched on it may
 * reword them, but its wording is used only if every number in it is in those facts and it gives no advice; otherwise the plain
 * summary is shown and the page says why. The figures behind the text can always be opened. English only: in tests no model kept
 * the goal names intact in Hindi (0 of 12), so the Hindi option was removed from the page (the API still accepts it).
 */
export default function ExplainPlan({ jobId, assistant }: { jobId: string | null; assistant: boolean }) {
  const [out, setOut] = useState<Explanation | null>(null);
  const [busy, setBusy] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!busy) return;
    const t0 = Date.now();
    const id = setInterval(() => setSeconds(Math.round((Date.now() - t0) / 1000)), 500);
    return () => clearInterval(id);
  }, [busy]);

  if (!jobId) return null;

  async function go() {
    setBusy(true);
    setSeconds(0);
    setError(null);
    try {
      setOut(await aiExplain(jobId as string, "en"));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Explain this in plain words"
      subtitle={assistant ? "A short summary of these results. The figures are written by the planner; the assistant only rewords them, and its wording is used only if every number matches." : "A short summary of these results, written from the figures."}
      className="print:hidden"
    >
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" onClick={() => void go()} disabled={busy}>
          {busy ? "Writing…" : out ? "Write it again" : "Explain"}
        </Button>
        {busy && (
          <p className="text-xs text-slate-500" role="status" aria-live="polite">
            {seconds}s{assistant ? ". A model on this computer is writing it; this can take a minute." : ""}
          </p>
        )}
      </div>
      {error && (
        <div className="mt-3">
          <Notice kind="error">{error}</Notice>
        </div>
      )}
      {out && (
        <div className="mt-4 space-y-3" role="region" aria-label="Plain-words summary">
          <div className="flex flex-wrap items-center gap-2">
            {out.source === "model" ? (
              <Chip tone="blue">Reworded by {out.model}, every number checked</Chip>
            ) : (
              <Chip tone="slate">Plain summary from the figures</Chip>
            )}
          </div>
          <p lang={out.language} className="whitespace-pre-line text-sm leading-relaxed text-slate-800">
            {out.text}
          </p>
          {out.source === "model" && (
            <p className="text-xs text-slate-600">
              The numbers match the results, but a model wrote the sentences and can still word something loosely. If a sentence looks odd, trust the figures below.
            </p>
          )}
          {out.note && <p className="text-xs text-amber-800">{out.note}</p>}
          <details className="text-xs text-slate-600">
            <summary className="cursor-pointer font-medium text-slate-700">The figures this is based on</summary>
            <ul className="mt-1.5 list-disc space-y-0.5 pl-5">
              {out.facts.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </ul>
          </details>
        </div>
      )}
    </Card>
  );
}
