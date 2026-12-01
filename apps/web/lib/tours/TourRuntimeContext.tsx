"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { api, ApiError, type TourState } from "../api";
import { useAuthContext } from "../AuthContext";
import { useMe } from "../MeContext";
import { useResource } from "../useResource";
import { useHelpTours } from "../help/useHelp";
import { toTourDefinitions } from "./fromApi";
import { hasUnacknowledgedReleaseTour, pickOnboardingTour, resolveStatus, shouldAutoOffer } from "./state";
import type { TourDefinition, TourStep } from "./types";

const BREADCRUMB_KEY = "dt-active-tour";

interface ActiveTour {
  tour: TourDefinition;
  steps: readonly TourStep[];
  stepIndex: number;
}

interface TourRuntimeValue {
  eligibleTours: TourDefinition[];
  tourStates: TourState[];
  activeTour: ActiveTour | null;
  hasBadge: boolean;
  start: (tourId: string) => void;
  next: () => void;
  back: () => void;
  skip: () => void;
  maybeLater: () => void;
  replay: (tourId: string) => void;
  /** Whether this viewer may run the tour at all (What's New "Show me"). */
  canLaunchTour: (tourId: string) => boolean;
}

const TourRuntimeContext = createContext<TourRuntimeValue | null>(null);

function readBreadcrumb(): { tourId: string; stepIndex: number } | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(BREADCRUMB_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeBreadcrumb(value: { tourId: string; stepIndex: number } | null) {
  if (typeof window === "undefined") return;
  try {
    if (value) window.sessionStorage.setItem(BREADCRUMB_KEY, JSON.stringify(value));
    else window.sessionStorage.removeItem(BREADCRUMB_KEY);
  } catch {
    // best-effort only
  }
}

export function TourRuntimeProvider({ children }: { children: React.ReactNode }) {
  const { me } = useMe();
  const { headers } = useAuthContext();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  // Suppressed entirely during an active View-As session - neither the
  // real admin's nor the previewed target's tour progress is touched.
  const viewingAs = !!me?.viewing_as;

  const statesResource = useResource<TourState[]>(
    `tour-states:${me?.user_id ?? "none"}`,
    () => api.listMyTourStates(headers),
    { enabled: !!headers && !!me?.user_id && !viewingAs },
  );
  const tourStates = useMemo(() => statesResource.data ?? [], [statesResource.data]);

  // Only tours the API says this viewer may see. If they can't be loaded there
  // are simply no tours: the portal itself is never blocked.
  const { data: toursData } = useHelpTours();
  const availableTours = useMemo(() => toTourDefinitions(toursData), [toursData]);
  const eligibleTours = useMemo(() => availableTours.filter((t) => t.listed), [availableTours]);

  const [activeTourId, setActiveTourId] = useState<string | null>(null);
  const [stepIndex, setStepIndex] = useState(0);

  // Restore a mid-tour breadcrumb once, on first mount, so a hard reload
  // doesn't flash "no tour" before /me/tours resolves. The backend's own
  // last_step_index (once loaded) remains the authoritative cross-device
  // position; this is purely a flash-of-no-tour guard.
  useEffect(() => {
    const crumb = readBreadcrumb();
    if (crumb) {
      setActiveTourId(crumb.tourId);
      setStepIndex(crumb.stepIndex);
    }
  }, []);

  const writeState = useCallback(
    (tourId: string, status: TourState["status"], idx: number) => {
      if (!headers || viewingAs) return;
      api.updateMyTourState(headers, tourId, { status, last_step_index: idx }).catch(() => {
        // Best-effort, mirrors UserSession's own convention.
      });
      statesResource.mutate((prev) => {
        const list = prev ?? [];
        const now = new Date().toISOString();
        const existing = list.find((s) => s.tour_id === tourId);
        if (existing && (existing.status === "completed" || existing.status === "skipped")) {
          // Idempotent replay locally too - never regress a terminal status.
          return list.map((s) => (s.tour_id === tourId ? { ...s, updated_at: now } : s));
        }
        const next: TourState = {
          tour_id: tourId,
          status,
          last_step_index: idx,
          completed_at: status === "completed" ? now : (existing?.completed_at ?? null),
          updated_at: now,
        };
        return existing ? list.map((s) => (s.tour_id === tourId ? next : s)) : [...list, next];
      });
    },
    [headers, viewingAs, statesResource],
  );

  const activeTour: ActiveTour | null = useMemo(() => {
    if (!activeTourId) return null;
    // A tour outside the recency window may still be replayed (e.g. from
    // What's New), but a stored breadcrumb or a replay() call can never run
    // a tour the API did not return for this viewer.
    const tour = availableTours.find((t) => t.tour_id === activeTourId);
    if (!tour) return null;
    const { steps } = tour;
    if (steps.length === 0) return null;
    return { tour, steps, stepIndex: Math.min(stepIndex, steps.length - 1) };
  }, [activeTourId, stepIndex, availableTours]);

  const start = useCallback(
    (tourId: string) => {
      setActiveTourId(tourId);
      setStepIndex(0);
      writeBreadcrumb({ tourId, stepIndex: 0 });
      writeState(tourId, "started", 0);
    },
    [writeState],
  );

  const replay = useCallback(
    (tourId: string) => {
      setActiveTourId(tourId);
      setStepIndex(0);
      writeBreadcrumb({ tourId, stepIndex: 0 });
      // Replaying never regresses a completed/skipped row - writeState's
      // local mutate and the backend upsert both keep that idempotent.
      writeState(tourId, "started", 0);
    },
    [writeState],
  );

  const endTour = useCallback(
    (status: "completed" | "skipped" | "maybe_later") => {
      if (!activeTour) return;
      writeState(activeTour.tour.tour_id, status, activeTour.stepIndex);
      setActiveTourId(null);
      setStepIndex(0);
      writeBreadcrumb(null);
    },
    [activeTour, writeState],
  );

  const next = useCallback(() => {
    if (!activeTour) return;
    const nextIndex = activeTour.stepIndex + 1;
    if (nextIndex >= activeTour.steps.length) {
      endTour("completed");
      return;
    }
    setStepIndex(nextIndex);
    writeBreadcrumb({ tourId: activeTour.tour.tour_id, stepIndex: nextIndex });
    writeState(activeTour.tour.tour_id, "started", nextIndex);
  }, [activeTour, endTour, writeState]);

  const back = useCallback(() => {
    if (!activeTour || activeTour.stepIndex === 0) return;
    const prevIndex = activeTour.stepIndex - 1;
    setStepIndex(prevIndex);
    writeBreadcrumb({ tourId: activeTour.tour.tour_id, stepIndex: prevIndex });
  }, [activeTour]);

  const skip = useCallback(() => endTour("skipped"), [endTour]);
  const maybeLater = useCallback(() => endTour("maybe_later"), [endTour]);

  // Auto-offer: once /me and tour-state have both loaded, and nothing is
  // already active, offer the single highest-priority due onboarding tour,
  // else the first due release tour. Never while viewing_as.
  useEffect(() => {
    if (viewingAs || activeTourId || !me || statesResource.loading || statesResource.data === undefined) return;

    const eligibleOnboardingIds = eligibleTours.filter((t) => t.type === "onboarding").map((t) => t.tour_id);
    const dueOnboardingIds = eligibleOnboardingIds.filter((id) => shouldAutoOffer(id, tourStates));
    const onboardingPick = pickOnboardingTour(dueOnboardingIds);
    if (onboardingPick) {
      setActiveTourId(onboardingPick);
      setStepIndex(0);
      if (resolveStatus(onboardingPick, tourStates) === "never_shown") {
        writeState(onboardingPick, "offered", 0);
      }
      return;
    }

    const dueRelease = eligibleTours.find((t) => t.type === "release" && shouldAutoOffer(t.tour_id, tourStates));
    if (dueRelease) {
      setActiveTourId(dueRelease.tour_id);
      setStepIndex(0);
      if (resolveStatus(dueRelease.tour_id, tourStates) === "never_shown") {
        writeState(dueRelease.tour_id, "offered", 0);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewingAs, me, statesResource.loading, statesResource.data, eligibleTours, tourStates]);

  // Navigate -> wait -> show: if the current step names a route and we're
  // not already exactly there - including query string, so a step that
  // only changes the Management tab (e.g. "/admin?tab=access" ->
  // "/admin?tab=team" while already on "/admin") still navigates rather
  // than silently relying on the destination page re-reading the URL -
  // push it. Resolution of "is the target now in the DOM" is left to
  // TourOverlay's own bounded poll.
  useEffect(() => {
    if (!activeTour) return;
    const step = activeTour.steps[activeTour.stepIndex];
    if (!step?.route) return;
    const [routePath, routeQuery = ""] = step.route.split("?");
    const currentQuery = searchParams.toString();
    if (pathname !== routePath || currentQuery !== routeQuery) {
      router.push(step.route);
    }
  }, [activeTour, pathname, searchParams, router]);

  const hasBadge = useMemo(() => hasUnacknowledgedReleaseTour(eligibleTours, tourStates), [eligibleTours, tourStates]);

  const canLaunchTour = useCallback(
    (tourId: string) => availableTours.some((t) => t.tour_id === tourId),
    [availableTours],
  );

  const value: TourRuntimeValue = {
    eligibleTours,
    tourStates,
    activeTour,
    hasBadge,
    start,
    next,
    back,
    skip,
    maybeLater,
    replay,
    canLaunchTour,
  };

  return <TourRuntimeContext.Provider value={value}>{children}</TourRuntimeContext.Provider>;
}

export function useTourRuntime(): TourRuntimeValue {
  const ctx = useContext(TourRuntimeContext);
  if (!ctx) {
    throw new Error("useTourRuntime must be used within TourRuntimeProvider");
  }
  return ctx;
}

export function isApiErrorIgnorable(e: unknown): boolean {
  return e instanceof ApiError;
}
