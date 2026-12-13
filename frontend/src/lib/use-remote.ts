"use client";

import { useEffect, useState } from "react";
import { ApiError } from "@/lib/api";

export interface Remote<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
}

interface Settled<T> {
  key: string;
  scope: string | undefined;
  data: T | null;
  error: ApiError | null;
}

/**
 * Load once per key. `loading` is derived: the stored result belongs to an older key.
 * With `keepWithin`, an older result from the same scope stays visible while the new key loads
 * (for example the same viewer at the previous minute), so a slider does not flash empty.
 */
export function useRemote<T>(key: string, load: () => Promise<T>, keepWithin?: string): Remote<T> {
  const [settled, setSettled] = useState<Settled<T> | null>(null);

  useEffect(() => {
    let current = true;
    load().then(
      (data) => current && setSettled({ key, scope: keepWithin, data, error: null }),
      (error: unknown) =>
        current &&
        setSettled({
          key,
          scope: keepWithin,
          data: null,
          error: error instanceof ApiError ? error : new ApiError(String(error), 0),
        }),
    );
    return () => {
      current = false;
    };
    // `load` is rebuilt on every render; the key names what it loads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const ready = settled !== null && settled.key === key;
  const kept = !ready && keepWithin !== undefined && settled !== null && settled.scope === keepWithin;
  return { data: ready || kept ? settled.data : null, error: ready ? settled.error : null, loading: !ready };
}
