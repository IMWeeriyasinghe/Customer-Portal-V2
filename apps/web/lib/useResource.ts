"use client";

/**
 * A tiny hand-rolled data-cache for the Management console. No dependency:
 * `refresh({ keys })` in AdminView was already a targeted-invalidation
 * primitive, and two panels (EffectiveAccessPanel, DerivedAccessSection)
 * already apply the server's returned entity instead of refetching - this just
 * generalises that so every Management list can do the same.
 *
 * - One module-level entry per resource key ("admin:users", "admin:relationships", ...).
 * - A concurrent second caller shares the first caller's in-flight promise.
 * - `mutate(updater)` transforms the cached value synchronously with NO network
 *   (used to splice a mutation's returned entity into the list).
 * - `invalidate(key)` marks the entry stale and does ONE shared background
 *   refetch for whatever components are currently subscribed.
 * - A 5-minute TTL bounds staleness for a resource nothing explicitly invalidates.
 */
import { useCallback, useEffect, useRef, useState } from "react";

const TTL_MS = 5 * 60 * 1000;

type Entry<T> = {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  fetchedAt: number;
  promise: Promise<void> | null;
  fetcher: (() => Promise<T>) | null;
  subscribers: Set<() => void>;
};

const store = new Map<string, Entry<unknown>>();

function getEntry<T>(key: string): Entry<T> {
  let entry = store.get(key) as Entry<T> | undefined;
  if (!entry) {
    entry = {
      data: undefined,
      error: undefined,
      loading: false,
      fetchedAt: 0,
      promise: null,
      fetcher: null,
      subscribers: new Set(),
    };
    store.set(key, entry as Entry<unknown>);
  }
  return entry;
}

function notify<T>(entry: Entry<T>): void {
  entry.subscribers.forEach((fn) => fn());
}

function runFetch<T>(key: string, fetcher: () => Promise<T>): Promise<void> {
  const entry = getEntry<T>(key);
  entry.fetcher = fetcher;
  if (entry.promise) return entry.promise;
  entry.loading = true;
  entry.error = undefined;
  notify(entry);
  const p = fetcher()
    .then((data) => {
      entry.data = data;
      entry.error = undefined;
      entry.fetchedAt = Date.now();
    })
    .catch((err) => {
      entry.error = err;
    })
    .finally(() => {
      entry.loading = false;
      entry.promise = null;
      notify(entry);
    });
  entry.promise = p;
  return p;
}

/** Replace a resource's cached value synchronously - no network. */
export function mutateResource<T>(key: string, updater: (prev: T | undefined) => T): void {
  const entry = getEntry<T>(key);
  entry.data = updater(entry.data);
  entry.fetchedAt = Date.now();
  notify(entry);
}

/** Mark a resource stale and do one shared background refetch for live subscribers. */
export function invalidateResource(key: string): void {
  const entry = store.get(key) as Entry<unknown> | undefined;
  if (!entry) return;
  entry.fetchedAt = 0;
  if (entry.fetcher && entry.subscribers.size > 0) {
    void runFetch(key, entry.fetcher);
  }
}

/** Drop a resource entirely (e.g. on sign-out / identity change). */
export function clearResource(key: string): void {
  store.delete(key);
}

export type ResourceHandle<T> = {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  /** Force a fresh fetch now. */
  refetch: () => Promise<void>;
  /** Apply a local transform with no network (splice in a mutation result). */
  mutate: (updater: (prev: T | undefined) => T) => void;
};

export function useResource<T>(
  key: string,
  fetcher: () => Promise<T>,
  opts?: { enabled?: boolean },
): ResourceHandle<T> {
  const enabled = opts?.enabled ?? true;
  const [, forceRender] = useState(0);
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    fetcherRef.current = fetcher;
  });

  useEffect(() => {
    if (!enabled) return;
    const entry = getEntry<T>(key);
    const rerender = () => forceRender((n) => n + 1);
    entry.subscribers.add(rerender);
    const stale = Date.now() - entry.fetchedAt > TTL_MS;
    if (entry.data === undefined || stale) {
      void runFetch(key, () => fetcherRef.current());
    }
    return () => {
      entry.subscribers.delete(rerender);
    };
  }, [key, enabled]);

  const entry = getEntry<T>(key);
  const refetch = useCallback(() => runFetch(key, () => fetcherRef.current()), [key]);
  const mutate = useCallback(
    (updater: (prev: T | undefined) => T) => mutateResource<T>(key, updater),
    [key],
  );

  return { data: entry.data, error: entry.error, loading: entry.loading, refetch, mutate };
}
