import { sanitise } from "./restore";
import type { Defaults, PlanRequest } from "./types";

const KEY = "goalwise.saved.v1";
const MAX_SAVED = 20;

export interface SavedPlan {
  id: string;
  name: string;
  savedAt: string;      // ISO time
  request: PlanRequest;
}

function read(): SavedPlan[] {
  try {
    const raw = JSON.parse(window.localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((p) => p && typeof p.id === "string" && typeof p.name === "string" && p.request) : [];
  } catch {
    return [];
  }
}

export const listSaved = (): SavedPlan[] => read().sort((a, b) => b.savedAt.localeCompare(a.savedAt));

/** Save under a name; saving again under the same name (ignoring case) replaces the earlier copy. */
export function savePlan(name: string, request: PlanRequest): SavedPlan[] {
  const clean = name.trim().slice(0, 60) || "Untitled plan";
  const rest = read().filter((p) => p.name.toLowerCase() !== clean.toLowerCase());
  const entry: SavedPlan = { id: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`, name: clean, savedAt: new Date().toISOString(), request };
  const all = [entry, ...rest].slice(0, MAX_SAVED);
  window.localStorage.setItem(KEY, JSON.stringify(all));
  return listSaved();
}

export function deleteSaved(id: string): SavedPlan[] {
  window.localStorage.setItem(KEY, JSON.stringify(read().filter((p) => p.id !== id)));
  return listSaved();
}

// ---- share links: the inputs travel in the URL fragment, so they never reach a server

const toB64 = (s: string) => {
  const bytes = new TextEncoder().encode(s);
  let bin = "";
  bytes.forEach((b) => (bin += String.fromCharCode(b)));
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
};
const fromB64 = (t: string) => {
  const bin = atob(t.replace(/-/g, "+").replace(/_/g, "/"));
  return new TextDecoder().decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
};

export function shareLink(req: PlanRequest): string {
  const { origin, pathname } = window.location;
  return `${origin}${pathname}#plan=${toB64(JSON.stringify(req))}`;
}

/** Inputs from a share link in the current URL, cleaned like any saved data; null if there is none or it is unusable. */
export function readShared(hash: string, d: Defaults): PlanRequest | null {
  const m = /^#plan=([A-Za-z0-9_-]+)$/.exec(hash);
  if (!m || m[1].length > 20000) return null;
  try {
    return sanitise(JSON.parse(fromB64(m[1])), d);
  } catch {
    return null;
  }
}
