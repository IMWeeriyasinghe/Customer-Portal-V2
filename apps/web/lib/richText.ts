/**
 * Announcement title/subtitle are stored as a small subset of inline HTML
 * (bold / italic / underline / strike, links, lists) plus emoji. The API
 * sanitizes on write (apps/api/app/services/html_sanitize.py is the single
 * source of truth for the allowlist) - this module is just the client-side
 * helpers for working with those values.
 */

/** Tags the editor is allowed to produce / the renderer expects. Mirrors the API allowlist. */
export const RICH_TEXT_TAGS = [
  "b",
  "strong",
  "i",
  "em",
  "u",
  "s",
  "strike",
  "a",
  "br",
  "p",
  "ul",
  "ol",
  "li",
  "span",
] as const;

/**
 * Plain-text projection of a rich-text value - for search matching, aria
 * labels, confirm dialogs, <title>, and any compact list cell where markup
 * would be noise. Uses the browser parser when available; a crude tag strip
 * is the SSR fallback.
 */
export function richTextToPlain(html: string | null | undefined): string {
  if (!html) return "";
  if (typeof document !== "undefined") {
    const el = document.createElement("div");
    el.innerHTML = html;
    return (el.textContent ?? "").replace(/\s+/g, " ").trim();
  }
  return html
    .replace(/<[^>]*>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** True when a rich-text value has no actual text once markup is removed. */
export function isRichTextEmpty(html: string | null | undefined): boolean {
  return richTextToPlain(html).length === 0;
}
