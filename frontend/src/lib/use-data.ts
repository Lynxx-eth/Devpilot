"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { get } from "./api";

/** Tell every mounted view (sidebar counts, dashboard) that data changed. */
export function announceChange() {
  window.dispatchEvent(new Event("devpilot:changed"));
}

export function useData<T>(path: string | null, { listen = false }: { listen?: boolean } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(path));
  const seq = useRef(0);

  const reload = useCallback(async () => {
    if (!path) return;
    const id = ++seq.current;
    try {
      const d = await get<T>(path);
      if (id === seq.current) {
        setData(d);
        setError(null);
      }
    } catch (e) {
      if (id === seq.current) setError(e instanceof Error ? e.message : "Couldn't load");
    } finally {
      if (id === seq.current) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    setLoading(Boolean(path));
    reload();
  }, [reload, path]);

  useEffect(() => {
    if (!listen) return;
    const h = () => reload();
    window.addEventListener("devpilot:changed", h);
    const t = setInterval(reload, 60_000);
    return () => {
      window.removeEventListener("devpilot:changed", h);
      clearInterval(t);
    };
  }, [listen, reload]);

  return { data, setData, error, loading, reload };
}
