"use client";

import { useOptionalHelpDrawer } from "@/lib/help/HelpDrawerContext";

/** Opens one guide beside the page. The API decides whether this person can read it. */
export function HelpLink({ article, about }: { article: string; about: string }) {
  const drawer = useOptionalHelpDrawer();
  if (!drawer) return null;
  return (
    <button
      type="button"
      onClick={() => drawer.openHelpDrawer(article)}
      className="inline-flex min-h-6 items-center rounded text-left text-xs font-medium underline underline-offset-2 focus-visible:outline-2"
      style={{ color: "#b9341b" }}
    >
      How does this work?{" "}
      <span className="sr-only">{about}</span>
    </button>
  );
}
