"use client";

/**
 * Per-record mutation state for the Management console.
 *
 * A mutation is keyed by the id of the row/card/field it affects. While it is
 * in flight only that control shows a spinner + verb label and only that
 * control is disabled; a second `run` for the same id is ignored (double-submit
 * guard). Security-sensitive changes stay pessimistic - nothing is applied
 * until the server responds - but `pendingId` is set synchronously so the
 * pending state is visible immediately. On failure the previous state is left
 * untouched and an inline error with a Retry affordance is exposed.
 *
 * There is deliberately no percentage: a single request has no measurable
 * stages, so callers render an indeterminate spinner.
 */
import { useCallback, useRef, useState } from "react";

export type MutationError = { id: string; message: string };

export type MutationHandle = {
  /** id of the row currently mutating, or null. */
  pendingId: string | null;
  /** id of the row that just succeeded (clears itself after ~2s), or null. */
  succeededId: string | null;
  /** the last failure (id + message), or null. */
  error: MutationError | null;
  /** true while any mutation from this handle is in flight. */
  isPending: boolean;
  /** true if this exact id is in flight. */
  isPendingId: (id: string) => boolean;
  /** run a mutation for `id`; ignored if `id` is already in flight. */
  run: <T>(
    id: string,
    fn: () => Promise<T>,
    opts?: { onSuccess?: (result: T) => void; onError?: (err: unknown) => void },
  ) => Promise<void>;
  /** clear the current error (e.g. when the user dismisses it). */
  clearError: () => void;
};

function messageOf(err: unknown): string {
  if (err && typeof err === "object" && "message" in err && typeof err.message === "string") {
    return err.message;
  }
  return "Something went wrong. Please try again.";
}

export function useMutation(): MutationHandle {
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [succeededId, setSucceededId] = useState<string | null>(null);
  const [error, setError] = useState<MutationError | null>(null);
  const inFlight = useRef<Set<string>>(new Set());
  const succeededTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const run = useCallback(
    async <T,>(
      id: string,
      fn: () => Promise<T>,
      opts?: { onSuccess?: (result: T) => void; onError?: (err: unknown) => void },
    ): Promise<void> => {
      if (inFlight.current.has(id)) return;
      inFlight.current.add(id);
      setPendingId(id);
      setError((e) => (e?.id === id ? null : e));
      try {
        const result = await fn();
        opts?.onSuccess?.(result);
        setSucceededId(id);
        if (succeededTimer.current) clearTimeout(succeededTimer.current);
        succeededTimer.current = setTimeout(() => setSucceededId(null), 2000);
      } catch (err) {
        setError({ id, message: messageOf(err) });
        opts?.onError?.(err);
      } finally {
        inFlight.current.delete(id);
        setPendingId((cur) => (cur === id && inFlight.current.size === 0 ? null : cur));
      }
    },
    [],
  );

  const isPendingId = useCallback((id: string) => inFlight.current.has(id), []);
  const clearError = useCallback(() => setError(null), []);

  return {
    pendingId,
    succeededId,
    error,
    isPending: pendingId !== null,
    isPendingId,
    run,
    clearError,
  };
}
