"use client";

import { useState } from "react";
import { deleteSaved, listSaved, savePlan, shareLink, type SavedPlan } from "@/lib/saved";
import type { PlanRequest } from "@/lib/types";
import { Button, focusRing } from "./ui";

/** Named copies of the inputs kept in this browser, plus a link that carries the inputs in its fragment. */
export default function SavedPlans({ req, onLoad }: { req: PlanRequest; onLoad: (r: PlanRequest) => void }) {
  const [items, setItems] = useState<SavedPlan[]>(() => (typeof window === "undefined" ? [] : listSaved()));
  const [name, setName] = useState("");
  const [msg, setMsg] = useState("");
  const [link, setLink] = useState("");

  const save = () => {
    try {
      setItems(savePlan(name, req));
      setMsg(`Saved “${name.trim() || "Untitled plan"}”.`);
      setName("");
    } catch {
      setMsg("Could not save: this browser is blocking local storage.");
    }
  };
  const share = async () => {
    const url = shareLink(req);
    setLink(url);
    try {
      await navigator.clipboard.writeText(url);
      setMsg("Share link copied to clipboard (contains your inputs in the URL fragment; never sent to server).");
    } catch {
      setMsg("Copy the link below (contains your inputs in the URL fragment).");
    }
  };

  return (
    <details className="rounded-2xl border border-slate-200/90 bg-white px-4 py-3 shadow-xs print:hidden">
      <summary className={`flex cursor-pointer items-center justify-between text-sm font-semibold text-slate-800 ${focusRing}`}>
        <span>
          Saved plans &amp; share link{" "}
          <span className="ml-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
            {items.length} saved locally
          </span>
        </span>
        <span className="text-xs font-normal text-slate-500">Save / Load / Share</span>
      </summary>
      <div className="mt-3.5 space-y-3 border-t border-slate-100 pt-3.5">
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-48 flex-1">
            <label htmlFor="save-name" className="block text-xs font-semibold uppercase tracking-wider text-slate-500">
              Save current inputs as
            </label>
            <input
              id="save-name"
              value={name}
              maxLength={60}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Base case 2026"
              onKeyDown={(e) => {
                if (e.key === "Enter") save();
              }}
              className={`mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm shadow-xs focus:border-blue-500 focus:outline-none ${focusRing}`}
            />
          </div>
          <Button variant="secondary" onClick={save}>
            Save locally
          </Button>
          <Button variant="secondary" onClick={share}>
            Copy share link
          </Button>
        </div>
        {link && (
          <input
            readOnly
            aria-label="Share link"
            value={link}
            onFocus={(e) => e.target.select()}
            className={`w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-600 ${focusRing}`}
          />
        )}
        {msg && (
          <p role="status" aria-live="polite" className="text-xs font-medium text-blue-700">
            {msg}
          </p>
        )}
        {items.length > 0 && (
          <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200">
            {items.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 hover:bg-slate-50/70">
                <span className="min-w-0">
                  <span className="block truncate text-sm font-semibold text-slate-900">{p.name}</span>
                  <span className="text-xs text-slate-500">
                    {new Date(p.savedAt).toLocaleString()} · {p.request.goals.length} goals
                  </span>
                </span>
                <span className="flex gap-1">
                  <Button
                    variant="ghost"
                    className="!px-3 !py-1.5 !text-xs"
                    onClick={() => {
                      onLoad(p.request);
                      setMsg(`Loaded “${p.name}”.`);
                    }}
                  >
                    Load
                  </Button>
                  <Button
                    variant="danger"
                    className="!px-3 !py-1.5 !text-xs"
                    onClick={() => {
                      setItems(deleteSaved(p.id));
                      setMsg(`Deleted “${p.name}”.`);
                    }}
                  >
                    Delete
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}
