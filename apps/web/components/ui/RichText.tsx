import type { ElementType } from "react";

/**
 * Renders an announcement's stored rich-text value (title / subtitle).
 *
 * The value is HTML that has ALREADY been sanitized server-side on every
 * create/update against a strict allowlist
 * (apps/api/app/services/html_sanitize.py) - scripts, event handlers,
 * javascript: URLs, style/class attributes, etc. cannot be present. That
 * is what makes dangerouslySetInnerHTML acceptable here. Only ever feed
 * this component values that came from the API's announcement fields.
 */
export function RichText({
  html,
  as,
  className,
}: {
  html: string;
  as?: ElementType;
  className?: string;
}) {
  const Tag = as ?? "span";
  return <Tag className={className} dangerouslySetInnerHTML={{ __html: html }} />;
}
