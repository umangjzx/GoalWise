"use client";

import { useEffect, useRef } from "react";

/**
 * Bring a freshly computed result into view when it landed well below the fold (long forms, phones), without moving
 * the page when it is already visible. Attach the returned ref to the results container.
 */
export function useReveal<T extends HTMLElement>(result: unknown) {
  const ref = useRef<T>(null);
  useEffect(() => {
    const el = ref.current;
    if (result && el && el.getBoundingClientRect().top > window.innerHeight * 0.65) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [result]);
  return ref;
}
