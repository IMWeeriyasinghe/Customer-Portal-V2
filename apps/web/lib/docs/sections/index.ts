import { GETTING_STARTED_SECTIONS } from "./gettingStarted";
import { MANAGEMENT_SECTIONS } from "./management";
import { TEAM_ACCESS_SECTIONS } from "./teamAccess";
import type { DocSection } from "../types";

export const ALL_DOC_SECTIONS: readonly DocSection[] = [
  ...GETTING_STARTED_SECTIONS,
  ...TEAM_ACCESS_SECTIONS,
  ...MANAGEMENT_SECTIONS,
];
