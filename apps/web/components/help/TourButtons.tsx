"use client";

import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";

/** One "Take the guided tour" button, for the first listed tour this person can run. Hidden during View-As. */
export function TourButtons({ tourIds, onStart }: { tourIds: string[]; onStart?: () => void }) {
  const { canLaunchTour, replay } = useTourRuntime();
  const tourId = tourIds.find(canLaunchTour);
  if (!tourId) return null;
  return (
    <button
      type="button"
      onClick={() => {
        onStart?.();
        replay(tourId);
      }}
      className="min-h-11 rounded-md border bg-white px-3 text-sm font-semibold focus-visible:outline-2"
      style={{ borderColor: "var(--dt-border-base)" }}
    >
      Take the guided tour
    </button>
  );
}
