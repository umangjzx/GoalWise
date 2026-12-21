"use client";

import { useEffect } from "react";
import { Button } from "@/components/ui";

/** Last line of defence: if a page throws, say so plainly and offer a way out, including clearing saved inputs. */
export default function Error({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  const clearSaved = () => {
    try {
      Object.keys(window.localStorage).filter((k) => k.startsWith("goalwise.")).forEach((k) => window.localStorage.removeItem(k));
    } catch {
      /* storage blocked: nothing to clear */
    }
    window.location.reload();
  };

  return (
    <div role="alert" className="mx-auto max-w-xl rounded-xl border border-red-200 bg-white p-6 shadow-sm">
      <h1 className="text-xl font-bold text-slate-900">Something went wrong on this page</h1>
      <p className="mt-2 text-sm text-slate-700">
        The page hit an unexpected problem. Trying again usually works. If it keeps happening, clear the inputs saved in this
        browser and start from the example.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="primary" onClick={() => retry()}>Try again</Button>
        <Button onClick={clearSaved}>Clear saved inputs and reload</Button>
      </div>
    </div>
  );
}
