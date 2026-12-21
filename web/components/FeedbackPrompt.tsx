"use client";

import { useState } from "react";
import { sendFeedback } from "@/lib/api";
import type { FeedbackPage } from "@/lib/types";
import { Button, Card } from "./ui";

type Clear = "yes" | "partly" | "no";
type Act = "yes" | "maybe" | "no";

const choice = (on: boolean) =>
  `rounded-xl border px-3.5 py-1.5 text-sm font-medium transition-colors ${
    on ? "border-slate-900 bg-slate-900 text-white" : "border-slate-300 bg-white text-slate-800 hover:bg-slate-50"
  }`;

/** Two questions and an optional comment after a result. Sends only the answers, never the numbers entered. */
export default function FeedbackPrompt({ page }: { page: FeedbackPage }) {
  const [clear, setClear] = useState<Clear | null>(null);
  const [act, setAct] = useState<Act | null>(null);
  const [comment, setComment] = useState("");
  const [state, setState] = useState<"open" | "sending" | "sent" | "error">("open");

  async function send() {
    if (!clear) return;
    setState("sending");
    try {
      await sendFeedback({ page, clear, would_act: act, comment: comment.trim() });
      setState("sent");
    } catch {
      setState("error");
    }
  }

  return (
    <Card title="Was this result clear?" subtitle="Two quick questions help us fix what confuses people." className="print:hidden">
      {state === "sent" ? (
        <p role="status" className="text-sm font-medium text-emerald-700">
          Thank you. Your answers were saved.
        </p>
      ) : (
        <div className="space-y-4">
          <div>
            <p className="text-sm font-medium text-slate-800">Could you tell what the result means?</p>
            <div className="mt-1.5 flex flex-wrap gap-2" role="radiogroup" aria-label="Was the result clear">
              {(["yes", "partly", "no"] as const).map((v) => (
                <button key={v} type="button" role="radio" aria-checked={clear === v} onClick={() => setClear(v)} className={choice(clear === v)}>
                  {v === "yes" ? "Yes" : v === "partly" ? "Partly" : "No"}
                </button>
              ))}
            </div>
          </div>
          {clear && (
            <>
              <div>
                <p className="text-sm font-medium text-slate-800">Would you act on it, for example change what you do with your money?</p>
                <div className="mt-1.5 flex flex-wrap gap-2" role="radiogroup" aria-label="Would you act on it">
                  {(["yes", "maybe", "no"] as const).map((v) => (
                    <button key={v} type="button" role="radio" aria-checked={act === v} onClick={() => setAct(v)} className={choice(act === v)}>
                      {v === "yes" ? "Yes" : v === "maybe" ? "Maybe" : "No"}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <label htmlFor={`fb-${page}`} className="block text-sm font-medium text-slate-800">
                  What was confusing or missing? <span className="font-normal text-slate-500">(optional)</span>
                </label>
                <textarea
                  id={`fb-${page}`}
                  value={comment}
                  maxLength={500}
                  rows={3}
                  onChange={(e) => setComment(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm shadow-xs focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/15"
                />
                <p className="mt-1 text-xs text-slate-500">Only your answers and this comment are sent. The numbers you entered are not. Please do not write personal details.</p>
              </div>
              {state === "error" && <p role="alert" className="text-sm text-red-700">Could not save that. Please try again.</p>}
              <Button variant="primary" onClick={() => void send()} disabled={state === "sending"}>
                {state === "sending" ? "Sending…" : "Send"}
              </Button>
            </>
          )}
        </div>
      )}
    </Card>
  );
}
