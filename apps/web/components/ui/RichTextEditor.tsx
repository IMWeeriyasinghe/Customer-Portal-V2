"use client";

import { useEffect, useRef } from "react";

/**
 * Small rich-text editor for announcement title / subtitle. Deliberately
 * minimal: an inline toolbar (bold, italic, underline, strikethrough, link,
 * bullet + numbered list) over a contentEditable region. Emoji are just
 * typed or pasted.
 *
 * Uses document.execCommand - deprecated but still universally supported and
 * by far the simplest thing that works for this scope (an internal admin
 * form). Whatever HTML this produces is re-sanitized server-side on save
 * (apps/api/app/services/html_sanitize.py), so it is never trusted as-is.
 *
 * Paste is forced to plain text so an admin can't paste styled markup from
 * Word/Docs and have it silently dropped (or worse) later.
 */

type Command = { label: string; title: string; run: (el: HTMLElement) => void };

const COMMANDS: Command[] = [
  { label: "B", title: "Bold (Ctrl+B)", run: () => document.execCommand("bold") },
  { label: "I", title: "Italic (Ctrl+I)", run: () => document.execCommand("italic") },
  { label: "U", title: "Underline (Ctrl+U)", run: () => document.execCommand("underline") },
  { label: "S", title: "Strikethrough", run: () => document.execCommand("strikeThrough") },
  {
    label: "Link",
    title: "Add or edit link",
    run: () => {
      const url = window.prompt("Link URL (https://…, mailto:…)");
      if (url == null) return;
      const trimmed = url.trim();
      if (trimmed === "") {
        document.execCommand("unlink");
        return;
      }
      if (!/^(https?:\/\/|mailto:)/i.test(trimmed)) {
        window.alert("Links must start with http://, https:// or mailto:");
        return;
      }
      document.execCommand("createLink", false, trimmed);
    },
  },
  { label: "• List", title: "Bulleted list", run: () => document.execCommand("insertUnorderedList") },
  { label: "1. List", title: "Numbered list", run: () => document.execCommand("insertOrderedList") },
  { label: "Clear", title: "Remove formatting", run: () => document.execCommand("removeFormat") },
];

export function RichTextEditor({
  value,
  onChange,
  ariaLabel,
  minHeight = "2.25rem",
  placeholder,
}: {
  value: string;
  onChange: (html: string) => void;
  ariaLabel: string;
  minHeight?: string;
  placeholder?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);

  // Push `value` into the DOM only when it actually differs from what's
  // rendered - and never mid-edit, which would collapse the caret.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (document.activeElement === el) return;
    if (el.innerHTML !== value) el.innerHTML = value ?? "";
  }, [value]);

  function emit() {
    if (ref.current) onChange(ref.current.innerHTML);
  }

  return (
    <div
      className="rte overflow-hidden rounded-md border text-sm"
      style={{ borderColor: "var(--dt-border-medium)" }}
    >
      <style>{RTE_STYLES}</style>
      <div className="rte-toolbar flex flex-wrap gap-0.5 border-b px-1 py-1" style={{ borderColor: "var(--dt-border-base)" }}>
        {COMMANDS.map((cmd) => (
          <button
            key={cmd.label}
            type="button"
            title={cmd.title}
            aria-label={cmd.title}
            className="rte-btn"
            // Keep focus/selection in the editor when the button is pressed.
            onMouseDown={(e) => {
              e.preventDefault();
              ref.current?.focus();
              cmd.run(ref.current!);
              emit();
            }}
          >
            {cmd.label}
          </button>
        ))}
      </div>
      <div
        ref={ref}
        role="textbox"
        aria-multiline="true"
        aria-label={ariaLabel}
        contentEditable
        suppressContentEditableWarning
        data-placeholder={placeholder ?? ""}
        className="rte-input px-2 py-1.5 outline-none"
        style={{ minHeight }}
        onInput={emit}
        onBlur={emit}
        onPaste={(e) => {
          e.preventDefault();
          const text = e.clipboardData.getData("text/plain");
          document.execCommand("insertText", false, text);
        }}
      />
    </div>
  );
}

const RTE_STYLES = `
  .rte-btn {
    min-width: 1.75rem;
    padding: 0.15rem 0.4rem;
    border-radius: 0.3rem;
    font-size: 0.75rem;
    font-weight: 600;
    color: var(--dt-text-secondary);
    background: var(--dt-surface-50);
    border: 1px solid var(--dt-border-base);
  }
  .rte-btn:hover { background: var(--dt-surface-100); }
  .rte-btn:active { background: var(--dt-pill-active-bg); color: var(--dt-pill-active-text); }
  .rte-input:empty::before {
    content: attr(data-placeholder);
    color: var(--dt-text-placeholder);
  }
  .rte-input a { color: var(--dt-brand-red); text-decoration: underline; }
  .rte-input ul { list-style: disc; padding-left: 1.25rem; }
  .rte-input ol { list-style: decimal; padding-left: 1.25rem; }
  .rte-input:focus-visible { outline: none; }
`;
