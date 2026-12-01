"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type AuthHeaders, type HelpArticle, type HelpHome, type HelpSearchResults, type HelpTours } from "../api";
import { useAuthContext } from "../AuthContext";
import { useMe } from "../MeContext";
import { accessIdentity } from "./access";

interface Loaded<T> {
  key: string;
  data?: T;
  error?: unknown;
}

/**
 * Loads one help resource. Deliberately not useResource, whose module-level
 * cache outlives the page: a result is returned only while the access key it
 * was loaded under is still current, so it can never be shown to a different
 * identity - not even for one render.
 */
function useHelpLoad<T extends { access: string }>(
  name: string | null,
  load: (headers: AuthHeaders, signal: AbortSignal) => Promise<T>,
) {
  const { headers, viewAsKey } = useAuthContext();
  const { me, refetchMe } = useMe();
  const key = me && name !== null ? `${accessIdentity(me, viewAsKey)}|${name}` : null;
  const [loaded, setLoaded] = useState<Loaded<T> | null>(null);
  const [attempt, setAttempt] = useState(0);
  const loadRef = useRef(load);
  const accessRef = useRef<{ key: string; access: string } | null>(null);
  useEffect(() => {
    loadRef.current = load;
  });

  useEffect(() => {
    if (!key || !headers) return;
    const controller = new AbortController();
    const run = () => {
      loadRef
        .current(headers, controller.signal)
        .then((data) => {
          if (controller.signal.aborted) return;
          const seen = accessRef.current;
          if (seen && seen.key === key && seen.access !== data.access) refetchMe();
          accessRef.current = { key, access: data.access };
          setLoaded({ key, data });
        })
        .catch((error: unknown) => {
          if (controller.signal.aborted) return;
          // Never keep showing content that could not be rechecked.
          setLoaded({ key, error });
        });
    };
    run();
    window.addEventListener("focus", run);
    return () => {
      window.removeEventListener("focus", run);
      controller.abort();
    };
  }, [key, headers, attempt, refetchMe]);

  const retry = useCallback(() => {
    setLoaded(null);
    setAttempt((n) => n + 1);
  }, []);
  const current = loaded && loaded.key === key ? loaded : null;
  return { data: current?.data, error: current?.error, loading: key !== null && current === null, retry };
}

export function useHelpHome() {
  return useHelpLoad<HelpHome>("home", (headers, signal) => api.getHelpHome(headers, signal));
}

export function useHelpArticle(id: string | null) {
  return useHelpLoad<HelpArticle>(id ? `article:${id}` : null, (headers, signal) =>
    api.getHelpArticle(headers, id ?? "", signal),
  );
}

export function useHelpTours() {
  return useHelpLoad<HelpTours>("tours", (headers, signal) => api.getHelpTours(headers, signal));
}

export function useHelpSearch(query: string) {
  return useHelpLoad<HelpSearchResults>(query ? `search:${query}` : null, (headers, signal) =>
    api.searchHelp(headers, query, signal),
  );
}

export function visibleArticleIds(home: HelpHome | undefined): Set<string> {
  return new Set(home?.categories.flatMap((c) => c.articles.map((a) => a.id)) ?? []);
}

export function articleHref(id: string, blockId = ""): string {
  return `/help?article=${encodeURIComponent(id)}${blockId ? `#${encodeURIComponent(blockId)}` : ""}`;
}
