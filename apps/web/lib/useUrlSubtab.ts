"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";

/**
 * A sub-tab kept in step with one URL parameter, so it can be linked to.
 * Only listed values are accepted, and the caller still enforces permissions.
 *
 * - The URL is read before the first render, so a link is never replaced by
 *   the default. With no parameter, the URL is left alone.
 * - A later navigation is followed, and a change made on the page is written
 *   back, so opening the same link again still works.
 */
export function useUrlSubtab<T extends string>(
  param: string,
  values: readonly T[],
  fallback: T,
): [T, Dispatch<SetStateAction<T>>] {
  const requested = useSearchParams().get(param);
  const wanted = values.find((v) => v === requested) ?? null;
  const [value, setValue] = useState<T>(wanted ?? fallback);
  const written = useRef(value);

  useEffect(() => {
    if (wanted) setValue(wanted);
  }, [wanted]);

  useEffect(() => {
    if (written.current === value) return;
    written.current = value;
    const params = new URLSearchParams(window.location.search);
    if (params.get(param) === value) return;
    params.set(param, value);
    window.history.replaceState(null, "", `${window.location.pathname}?${params.toString()}`);
  }, [param, value]);

  return [value, setValue];
}
