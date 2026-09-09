"use client";

/**
 * The one server-driven table primitive for the Management console
 * (architecture plan §10). Owns page / page-size / search / column-sort /
 * column-filter state, debounces the free-text search, reflects everything
 * into the URL query string under a per-table `urlKey` prefix (so two
 * tables on one screen never collide and a reload / shared link restores
 * the exact view - this is what satisfies the state-preservation
 * requirement), and calls a caller-supplied `fetcher` that maps the query
 * to one `apiFetchPaged` call.
 *
 * Two modes:
 *  - "offset" (default) - bounded admin lists. `page` / `totalPages` from
 *    the X-Total-* headers.
 *  - "keyset" - append-only logs. Forward paging via `nextCursor`; a
 *    cursor stack gives a working "previous". Changing any sort/filter/q
 *    resets the stack.
 *
 * No dependency; mirrors the hand-rolled useResource / useMutation style.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { PagedResult } from "./api";

export type SortDir = "asc" | "desc";

export interface ServerTableQuery {
  page: number;
  pageSize: number;
  q: string;
  sort: string | null;
  dir: SortDir;
  filters: Record<string, string>;
  /** keyset mode only: the cursor for the page being requested (null = first page). */
  cursor: string | null;
}

export interface ServerTableHandle<T> {
  rows: T[];
  loading: boolean;
  error: unknown;
  /** offset mode: 1-based current page. keyset mode: 1-based depth in the cursor stack. */
  page: number;
  totalPages: number;
  totalCount: number | null;
  hasNext: boolean;
  hasPrev: boolean;
  query: ServerTableQuery;
  q: string;
  sort: string | null;
  dir: SortDir;
  filters: Record<string, string>;
  setPage: (page: number) => void;
  nextPage: () => void;
  prevPage: () => void;
  setPageSize: (size: number) => void;
  /** Sets the debounced search term. */
  setQ: (value: string) => void;
  /** Click a column header: same column flips dir, a new column sorts desc-first for logs / asc-first otherwise. */
  toggleSort: (col: string, opts?: { firstDir?: SortDir }) => void;
  setFilter: (key: string, value: string) => void;
  clearFilters: () => void;
  reload: () => void;
  /** Splice a mutation's returned entity into the current page with no refetch. */
  mutateRow: (match: (row: T) => boolean, updater: (row: T) => T) => void;
  removeRow: (match: (row: T) => boolean) => void;
}

function readParams(): URLSearchParams {
  if (typeof window === "undefined") return new URLSearchParams();
  return new URLSearchParams(window.location.search);
}

function writeParams(next: URLSearchParams): void {
  if (typeof window === "undefined") return;
  const qs = next.toString();
  const url = qs ? `${window.location.pathname}?${qs}` : window.location.pathname;
  window.history.replaceState(null, "", url);
}

export function useServerTable<T>(opts: {
  urlKey: string;
  fetcher: (q: ServerTableQuery) => Promise<PagedResult<T>>;
  enabled?: boolean;
  mode?: "offset" | "keyset";
  defaultSort?: { col: string; dir: SortDir } | null;
  defaultPageSize?: number;
  /** Filter param names this table understands - only these are read from / written to the URL. */
  filterKeys?: readonly string[];
  debounceMs?: number;
}): ServerTableHandle<T> {
  const {
    urlKey,
    fetcher,
    enabled = true,
    mode = "offset",
    defaultSort = null,
    defaultPageSize = 25,
    filterKeys = [],
    debounceMs = 300,
  } = opts;

  const pfx = `${urlKey}.`;
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    fetcherRef.current = fetcher;
  });

  // ---- initial state from the URL -------------------------------------
  const initial = useMemo(() => {
    const p = readParams();
    const f: Record<string, string> = {};
    for (const k of filterKeys) {
      const v = p.get(pfx + k);
      if (v) f[k] = v;
    }
    return {
      page: Math.max(1, Number(p.get(pfx + "page")) || 1),
      pageSize: Math.max(1, Number(p.get(pfx + "size")) || defaultPageSize),
      q: p.get(pfx + "q") || "",
      sort: p.get(pfx + "sort") || defaultSort?.col || null,
      dir: (p.get(pfx + "dir") as SortDir) || defaultSort?.dir || "desc",
      filters: f,
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const [page, setPageRaw] = useState(initial.page);
  const [pageSize, setPageSizeRaw] = useState(initial.pageSize);
  const [qInput, setQInput] = useState(initial.q);
  const [q, setQDebounced] = useState(initial.q);
  const [sort, setSort] = useState<string | null>(initial.sort);
  const [dir, setDir] = useState<SortDir>(initial.dir);
  const [filters, setFilters] = useState<Record<string, string>>(initial.filters);

  // keyset cursor stack: cursorStack[i] is the cursor that produced page i+1.
  const [cursorStack, setCursorStack] = useState<(string | null)[]>([null]);

  const [rows, setRows] = useState<T[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [totalPages, setTotalPages] = useState(1);
  const [totalCount, setTotalCount] = useState<number | null>(null);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  // ---- debounce the free-text search --------------------------------
  useEffect(() => {
    const t = setTimeout(() => setQDebounced(qInput), debounceMs);
    return () => clearTimeout(t);
  }, [qInput, debounceMs]);

  // ---- reflect state into the URL ----------------------------------
  useEffect(() => {
    const p = readParams();
    const set = (k: string, v: string | number | null) => {
      if (v === null || v === "" || v === undefined) p.delete(pfx + k);
      else p.set(pfx + k, String(v));
    };
    set("page", page > 1 ? page : null);
    set("size", pageSize !== defaultPageSize ? pageSize : null);
    set("q", q || null);
    set("sort", sort && (!defaultSort || sort !== defaultSort.col || dir !== defaultSort.dir) ? sort : null);
    set("dir", sort && (!defaultSort || sort !== defaultSort.col || dir !== defaultSort.dir) ? dir : null);
    for (const k of filterKeys) set(k, filters[k] || null);
    writeParams(p);
  }, [page, pageSize, q, sort, dir, filters, pfx, defaultPageSize, defaultSort, filterKeys]);

  // ---- a filter / sort / search change resets to the first page ----
  const firstRun = useRef(true);
  useEffect(() => {
    if (firstRun.current) {
      firstRun.current = false;
      return;
    }
    setPageRaw(1);
    setCursorStack([null]);
  }, [q, sort, dir, filters, pageSize]);

  // ---- fetch ------------------------------------------------------
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    const cursor = mode === "keyset" ? cursorStack[page - 1] ?? null : null;
    const queryObj: ServerTableQuery = { page, pageSize, q, sort, dir, filters, cursor };
    fetcherRef
      .current(queryObj)
      .then((res: PagedResult<T>) => {
        if (cancelled) return;
        setRows(res.items);
        setTotalCount(res.totalCount);
        setNextCursor(res.nextCursor);
        if (mode === "offset") {
          setTotalPages(res.totalPages ?? 1);
        }
      })
      .catch((e) => {
        if (!cancelled) setError(e);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [enabled, mode, page, pageSize, q, sort, dir, filters, cursorStack, reloadTick]);

  // ---- controls -------------------------------------------------
  const setPage = useCallback(
    (next: number) => {
      if (mode === "keyset") return; // keyset paging is next/prev only
      setPageRaw(Math.max(1, next));
    },
    [mode],
  );

  const nextPage = useCallback(() => {
    if (mode === "keyset") {
      if (!nextCursor) return;
      setCursorStack((s) => {
        const copy = s.slice(0, page);
        copy[page] = nextCursor;
        return copy;
      });
      setPageRaw((p) => p + 1);
    } else {
      setPageRaw((p) => (p < totalPages ? p + 1 : p));
    }
  }, [mode, nextCursor, page, totalPages]);

  const prevPage = useCallback(() => {
    setPageRaw((p) => Math.max(1, p - 1));
  }, []);

  const toggleSort = useCallback(
    (col: string, o?: { firstDir?: SortDir }) => {
      setSort((curCol) => {
        if (curCol === col) {
          setDir((d) => (d === "asc" ? "desc" : "asc"));
          return col;
        }
        setDir(o?.firstDir ?? "asc");
        return col;
      });
    },
    [],
  );

  const setFilter = useCallback((key: string, value: string) => {
    setFilters((f) => {
      const next = { ...f };
      if (value) next[key] = value;
      else delete next[key];
      return next;
    });
  }, []);

  const clearFilters = useCallback(() => {
    setFilters({});
    setQInput("");
  }, []);

  const reload = useCallback(() => setReloadTick((t) => t + 1), []);

  const mutateRow = useCallback(
    (match: (row: T) => boolean, updater: (row: T) => T) =>
      setRows((rs) => rs.map((r) => (match(r) ? updater(r) : r))),
    [],
  );
  const removeRow = useCallback(
    (match: (row: T) => boolean) => setRows((rs) => rs.filter((r) => !match(r))),
    [],
  );

  const query: ServerTableQuery = {
    page,
    pageSize,
    q,
    sort,
    dir,
    filters,
    cursor: mode === "keyset" ? cursorStack[page - 1] ?? null : null,
  };

  return {
    rows,
    loading,
    error,
    page,
    totalPages: mode === "keyset" ? page + (nextCursor ? 1 : 0) : totalPages,
    totalCount,
    hasNext: mode === "keyset" ? Boolean(nextCursor) : page < totalPages,
    hasPrev: page > 1,
    query,
    q: qInput,
    sort,
    dir,
    filters,
    setPage,
    nextPage,
    prevPage,
    setPageSize: setPageSizeRaw,
    setQ: setQInput,
    toggleSort,
    setFilter,
    clearFilters,
    reload,
    mutateRow,
    removeRow,
  };
}
