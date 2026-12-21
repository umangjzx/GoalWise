"use client";

import { useEffect } from "react";

/**
 * The planner used to live at "/". Old share links (/#plan=...) and tool handoffs (/?handoff=1) still point there, so send them
 * on to /plan with the query and fragment intact. Anything else is the ordinary landing page and is left alone.
 */
export default function LegacyRedirect() {
  useEffect(() => {
    const { search, hash } = window.location;
    if (search.includes("handoff=") || hash.startsWith("#plan=")) window.location.replace(`/plan${search}${hash}`);
  }, []);
  return null;
}
