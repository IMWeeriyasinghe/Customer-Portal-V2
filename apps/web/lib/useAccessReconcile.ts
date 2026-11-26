"use client";

/**
 * Bounded, row-scoped access reconciliation for the Users table (Issue 1).
 *
 * After a role save the client already has an authoritative `AdminUser` from
 * the mutation response and has applied it via `useServerTable.setAuthoritativeRow`.
 * This hook then makes ONE immediate targeted re-read of that user's detail
 * endpoint and, if the persisted assignable-role projection does not yet match
 * the submitted set, retries with a short bounded backoff. It stops on the first
 * match (re-asserting the confirmed row and releasing the table overlay); on
 * exhaustion it keeps the best-known state and surfaces a "Retry refresh" notice.
 *
 * It is a property of the ROW, not of the editor - closing the role editor never
 * cancels it. Cancellation happens only on: unmount, a newer save for the SAME
 * user (stale generation), the row being removed, or an explicit `cancel()`.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { api, type AdminUser, type AuthHeaders } from "./api";

/** One immediate attempt, then up to four delayed retries. */
const BACKOFF_MS = [250, 500, 1000, 2000] as const;

export interface AccessReconcileHandle {
  /** userId currently being reconciled, or null. */
  reconcilingId: string | null;
  /** userId whose reconciliation timed out without confirmation, or null. */
  timedOutId: string | null;
  isReconciling: (userId: string) => boolean;
  /** Start (or restart, superseding any in-flight loop) reconciliation for a user. */
  start: (userId: string, expectedAssignableRoles: readonly string[]) => void;
  /** Explicitly stop reconciliation for a user (e.g. its row was removed). */
  cancel: (userId: string) => void;
}

export function useAccessReconcile(opts: {
  headers: AuthHeaders;
  assignableRoleKeys: readonly string[];
  /** Apply the confirmed authoritative user (splices the row + refreshes access_basis). */
  onConfirmed: (user: AdminUser) => void;
}): AccessReconcileHandle {
  const { headers, assignableRoleKeys, onConfirmed } = opts;

  const [reconcilingId, setReconcilingId] = useState<string | null>(null);
  const [timedOutId, setTimedOutId] = useState<string | null>(null);

  const genRef = useRef<Map<string, number>>(new Map());
  const abortRef = useRef<Map<string, AbortController>>(new Map());
  const timerRef = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map());
  const mountedRef = useRef(true);

  // Latest values in refs so the recursive loop doesn't need them as deps.
  const headersRef = useRef(headers);
  const keysRef = useRef(assignableRoleKeys);
  const confirmedRef = useRef(onConfirmed);
  useEffect(() => {
    headersRef.current = headers;
    keysRef.current = assignableRoleKeys;
    confirmedRef.current = onConfirmed;
  });

  const teardown = useCallback((userId: string) => {
    abortRef.current.get(userId)?.abort();
    abortRef.current.delete(userId);
    const t = timerRef.current.get(userId);
    if (t) clearTimeout(t);
    timerRef.current.delete(userId);
  }, []);

  useEffect(
    () => () => {
      mountedRef.current = false;
      for (const c of abortRef.current.values()) c.abort();
      for (const t of timerRef.current.values()) clearTimeout(t);
    },
    [],
  );

  const projection = useCallback(
    (roles: readonly string[] | undefined) =>
      (roles ?? []).filter((r) => keysRef.current.includes(r)).slice().sort(),
    [],
  );

  const settle = useCallback(
    (userId: string, timedOut: boolean) => {
      teardown(userId);
      genRef.current.delete(userId);
      setReconcilingId((cur) => (cur === userId ? null : cur));
      setTimedOutId((cur) => (timedOut ? userId : cur === userId ? null : cur));
    },
    [teardown],
  );

  // A ref breaks the self-reference so the retry timer can call back in.
  const attemptRef = useRef<
    (userId: string, expectedSorted: string[], index: number, myGen: number) => void
  >(() => {});

  const attempt = useCallback(
    (userId: string, expectedSorted: string[], index: number, myGen: number) => {
      if (!mountedRef.current || genRef.current.get(userId) !== myGen) return;
      const ac = new AbortController();
      abortRef.current.set(userId, ac);

      const retryOrGiveUp = () => {
        if (!mountedRef.current || genRef.current.get(userId) !== myGen) return;
        if (index >= BACKOFF_MS.length) {
          settle(userId, /* timedOut */ true);
          return;
        }
        const t = setTimeout(
          () => attemptRef.current(userId, expectedSorted, index + 1, myGen),
          BACKOFF_MS[index],
        );
        timerRef.current.set(userId, t);
      };

      api
        .getAdminUserDetail(headersRef.current, userId, { signal: ac.signal })
        .then((detail) => {
          if (!mountedRef.current || genRef.current.get(userId) !== myGen) return;
          const persisted = projection(detail.roles);
          const matches =
            persisted.length === expectedSorted.length &&
            persisted.every((r, i) => r === expectedSorted[i]);
          if (matches) {
            settle(userId, /* timedOut */ false);
            confirmedRef.current(detail as AdminUser);
            return;
          }
          retryOrGiveUp();
        })
        .catch((err) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          retryOrGiveUp();
        });
    },
    [projection, settle],
  );
  useEffect(() => {
    attemptRef.current = attempt;
  }, [attempt]);

  const start = useCallback(
    (userId: string, expectedAssignableRoles: readonly string[]) => {
      const myGen = (genRef.current.get(userId) ?? 0) + 1;
      genRef.current.set(userId, myGen);
      teardown(userId); // supersede any older loop for this user
      setReconcilingId(userId);
      setTimedOutId((cur) => (cur === userId ? null : cur));
      attempt(userId, expectedAssignableRoles.slice().sort(), 0, myGen);
    },
    [teardown, attempt],
  );

  const cancel = useCallback(
    (userId: string) => {
      genRef.current.delete(userId);
      teardown(userId);
      setReconcilingId((cur) => (cur === userId ? null : cur));
      setTimedOutId((cur) => (cur === userId ? null : cur));
    },
    [teardown],
  );

  return {
    reconcilingId,
    timedOutId,
    isReconciling: (userId: string) => reconcilingId === userId,
    start,
    cancel,
  };
}
