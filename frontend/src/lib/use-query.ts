"use client";

import { useEffect, useState } from "react";

/** Read a URL query value once on mount (avoids a Suspense boundary for useSearchParams). */
export function useQueryParam(name: string) {
  const [value, setValue] = useState<string | null>(null);
  useEffect(() => {
    setValue(new URLSearchParams(window.location.search).get(name));
  }, [name]);
  return value;
}

export function clearQuery() {
  window.history.replaceState(null, "", window.location.pathname + window.location.hash);
}
