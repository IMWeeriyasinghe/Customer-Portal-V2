import type { DocSection } from "./types";

/**
 * Whether a doc section matches a (lowercase, trimmed) search query.
 * Considers title, summary, keywords, content, steps, notes and
 * scenarios - not just the title, per the Phase 1.5 uplift's explicit
 * requirement that search cover "title, headings, keywords, feature
 * names, explanatory text".
 */
export function matchesDocSearch(section: DocSection, query: string): boolean {
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return true;
  const haystack = [
    section.title,
    section.summary,
    ...(section.keywords ?? []),
    ...section.content,
    ...(section.steps ?? []),
    ...(section.notes ?? []),
    ...(section.scenarios ?? []),
  ]
    .join(" \n ")
    .toLowerCase();
  // Every token must appear somewhere in the section (AND across tokens,
  // not confined to one field) - a multi-word query like "client manager
  // access" should match a section whose title says "Client Manager" and
  // whose body separately discusses "access", not require the exact
  // three-word phrase to appear verbatim.
  return tokens.every((t) => haystack.includes(t));
}

export function searchDocSections(sections: readonly DocSection[], query: string): DocSection[] {
  return sections.filter((s) => matchesDocSearch(s, query));
}
