"use client";

import { useEffect, useRef, useState } from "react";
import { aiIntake } from "@/lib/api";
import type { IntakeDraft } from "@/lib/types";
import { Button, Card, Chip, Notice } from "./ui";

const EXAMPLE =
  "I'm 38 and we can invest about 75k a month. We have 8 lakh in mutual funds and 4 lakh in fixed deposits. Our daughter's college will cost around 20 lakh in 4 years, we want a 25 lakh down payment for a house in 3 years, and I'd like to retire at 60.";

/**
 * "Describe your situation": a few sentences become a draft of the form, to be reviewed and loaded.
 * The assistant only reads. Every number it returns was found in the person's own text, what it could not find is listed
 * as "please check", and what had to be assumed is listed as "assumed". Nothing is solved from here.
 */
export default function DescribeBox({ model, onUse }: { model: string | null; onUse: (d: IntakeDraft) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [draft, setDraft] = useState<IntakeDraft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const token = useRef(0);

  useEffect(() => {
    if (!busy) return;
    const t0 = Date.now();
    const id = setInterval(() => setSeconds(Math.round((Date.now() - t0) / 1000)), 500);
    return () => clearInterval(id);
  }, [busy]);
  useEffect(() => () => { token.current++; }, []);

  async function read() {
    const mine = ++token.current;
    setBusy(true);
    setSeconds(0);
    setError(null);
    setDraft(null);
    setLoaded(false);
    try {
      const d = await aiIntake(text.trim());
      if (token.current === mine) setDraft(d);
    } catch (e) {
      if (token.current === mine) setError((e as Error).message);
    } finally {
      if (token.current === mine) setBusy(false);
    }
  }

  function discard() {
    token.current++;
    setBusy(false);
    setDraft(null);
    setError(null);
  }

  const tooShort = text.trim().length < 15;
  return (
    <Card
      title="Or describe your situation in your own words"
      subtitle="A few sentences about what you can invest, what you have, and what you are saving for. The assistant fills in the form for you to review. It does not run the plan."
      className="print:hidden"
    >
      <label htmlFor="describe-text" className="sr-only">
        Describe your savings and goals
      </label>
      <textarea
        id="describe-text"
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxLength={1500}
        rows={4}
        placeholder={EXAMPLE}
        disabled={busy}
        className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 disabled:bg-slate-50"
      />
      <div className="mt-2.5 flex flex-wrap items-center gap-3">
        <Button variant="primary" onClick={() => void read()} disabled={busy || tooShort}>
          {busy ? "Reading…" : "Fill the form from this"}
        </Button>
        {!busy && text.length === 0 && (
          <Button variant="secondary" onClick={() => setText(EXAMPLE)}>
            Use an example
          </Button>
        )}
        {busy && (
          <Button variant="secondary" onClick={discard}>
            Cancel
          </Button>
        )}
        <p className="text-xs text-slate-500" role="status" aria-live="polite">
          {busy
            ? `${seconds}s. A model running on this computer is reading it; the first time can take up to a minute.`
            : `Your words go only to the assistant model (${model ?? "local"}) that this server runs, and are not stored.`}
        </p>
      </div>

      {error && (
        <div className="mt-3">
          <Notice kind="error">{error}</Notice>
        </div>
      )}

      {draft && !loaded && (
        <div className="mt-4 space-y-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4" role="region" aria-label="What the assistant understood">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-slate-900">What it understood</h3>
            <Chip tone="slate">{draft.model} · {draft.seconds}s</Chip>
          </div>
          {draft.understood.length > 0 ? (
            <ul className="list-disc space-y-0.5 pl-5 text-sm text-slate-800">
              {draft.understood.map((u) => (
                <li key={u}>{u}</li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-700">Nothing could be read with confidence. Try adding your age, what you can invest, and each goal with an amount and a timing.</p>
          )}
          {draft.check.length > 0 && (
            <Notice kind="warn" title="Please check">
              <ul className="list-disc space-y-0.5 pl-4">
                {draft.check.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            </Notice>
          )}
          {draft.assumed.length > 0 && (
            <Notice kind="info" title="Assumed, because your text did not say">
              <ul className="list-disc space-y-0.5 pl-4">
                {draft.assumed.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </Notice>
          )}
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="primary"
              onClick={() => {
                onUse(draft);
                setLoaded(true);
              }}
              disabled={draft.understood.length === 0}
            >
              Load into the form
            </Button>
            <Button variant="secondary" onClick={discard}>
              Discard
            </Button>
            <p className="text-xs text-slate-500">
              {draft.valid ? "The draft is complete. " : "The draft has gaps you will need to fill. "}Check each step before you run the plan.
            </p>
          </div>
        </div>
      )}
      {loaded && (
        <div className="mt-3">
          <Notice kind="success">Loaded into the form below. Look through each step, fix anything that is wrong, and then run the plan.</Notice>
        </div>
      )}
    </Card>
  );
}
