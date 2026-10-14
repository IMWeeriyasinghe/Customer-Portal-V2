import { ONBOARDING_TOURS } from "./onboarding";
import { RELEASE_TOURS } from "./releases";
import type { TourDefinition } from "../types";

export * from "./onboarding";
export * from "./releases";

export const ALL_TOURS: readonly TourDefinition[] = [...ONBOARDING_TOURS, ...RELEASE_TOURS];
