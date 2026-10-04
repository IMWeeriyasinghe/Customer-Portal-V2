"use client";

import { createPortal } from "react-dom";
import { useEffect, useId, useMemo, useRef, useState } from "react";

import { InlineLoader } from "../admin/InlineLoader";

export interface ComboboxOption {
  value: string;
  label: string;
  /** Optional secondary line rendered muted, below label, in the dropdown only (e.g. an email under a display name). */
  sublabel?: string;
  /** Optional extra text to match against when filtering, in addition to label/sublabel (defaults to label + sublabel). */
  searchText?: string;
}

// Shared control-height standard (42px desktop) used by every filter/
// picker control across Assigned Team, Leave and Admin. This now resolves
// to globals.css's `.dt-control-h` (height: var(--dt-control-height))
// rather than a hard-coded `h-10.5` literal, so the standard this comment
// has always described lives in exactly one place and Admin's own form
// controls can share it.
export const CONTROL_HEIGHT_CLS = "dt-control-h";

/**
 * Generic, accessible single-select filterable listbox (UAT Round 3 §5) -
 * the shared replacement for every non-trivial <select> filter over a
 * substantial, already-authorized/already-fetched option list (Assigned
 * Team, Leave, Admin pickers). Built entirely from existing tokens, no
 * new dependency. Callers supply the full option list, including an
 * "All ..."/clear-equivalent option with value="" where that semantic
 * applies - this component has no opinion on what "cleared" means.
 *
 * ARIA combobox/listbox pattern: a text input owns role="combobox" with
 * aria-expanded/aria-controls/aria-activedescendant; the popup is
 * role="listbox" with role="option" children. Typing filters case-
 * insensitively (client-side, no debounce - option lists here are
 * already-fetched in-memory arrays, not a new network fetch).
 *
 * The popup is rendered through a portal into document.body and
 * positioned with `position: fixed` from the input's own bounding rect
 * (recomputed on open/scroll/resize) rather than relying on CSS
 * position:absolute inside the input's normal parent chain - any
 * ancestor with overflow:hidden/auto (a table's horizontal-scroll
 * wrapper, a scrollable panel, etc.) would otherwise clip the popup no
 * matter how high its z-index is. This is what actually fixes "the
 * dropdown opens behind/gets cut off by the table" - a z-index alone
 * cannot fix clipping caused by an ancestor's overflow.
 */
export function Combobox({
  label,
  value,
  onChange,
  options,
  placeholder,
  emptyMessage = "No matches",
  className,
  menuWidth,
  disabled = false,
  onQueryChange,
  loading = false,
  filterMode = "client",
  allowFreeText = false,
  onFreeTextSubmit,
  showDropdownIndicator = false,
  leadingIcon,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: ComboboxOption[];
  placeholder?: string;
  emptyMessage?: string;
  className?: string;
  disabled?: boolean;
  /** Minimum popup width in pixels (defaults to the input's own width) - use for pickers whose options carry long text (e.g. email addresses). */
  menuWidth?: number;
  /**
   * v2.10.0 (Access Lookup async combobox, Proposal B). Fires on every
   * raw keystroke with the current query text - the caller owns its own
   * debounce/stale-request guard and decides when to actually fetch (and
   * when to update `options`). Optional; existing callers that never pass
   * it are completely unaffected.
   */
  onQueryChange?: (query: string) => void;
  /**
   * Shows a non-blocking loading row in the dropdown while the caller's
   * async search is in flight (no effect unless `onQueryChange` is also
   * used). v2.11.1: when `showDropdownIndicator` is also set, this
   * additionally swaps the chevron for an inline spinner inside the field
   * itself for the same duration - both signals share one `loading` flag,
   * never diverge.
   */
  loading?: boolean;
  /**
   * "client" (default, unchanged behaviour): this component re-filters
   * `options` against `query` itself. "server": `options` is already the
   * caller's authoritative, already-filtered result set (e.g. a backend
   * search that also matches fields - like client_names - this
   * component has no visibility into) - rendered as-is, never re-filtered
   * client-side, which would otherwise incorrectly drop a server match
   * whose matching field isn't in `label`/`sublabel`/`searchText`.
   */
  filterMode?: "client" | "server";
  /** Lets a query that matches no suggestion still be submitted (e.g. a manually-typed, valid email absent from the suggestion list). No effect unless onFreeTextSubmit is also provided. */
  allowFreeText?: boolean;
  /** Called on Enter when allowFreeText is true, nothing is highlighted, and the query is non-empty. Receives the raw trimmed query text. */
  onFreeTextSubmit?: (query: string) => void;
  /**
   * v2.11.0 - opt-in only, every existing caller defaults to `false` and
   * is visually unchanged. Renders a visible chevron on the right edge of
   * the input, purely decorative (`aria-hidden`) since the input's own
   * `role="combobox"`/`aria-expanded` already carries the real semantics
   * for assistive tech - clicking it opens the popup exactly like
   * focusing the input does, it does not add a second way to "know"
   * state.
   */
  showDropdownIndicator?: boolean;
  /**
   * v2.11.0 - opt-in only. An icon (e.g. a search glyph) rendered on the
   * left edge of the input, purely decorative (caller must mark it
   * `aria-hidden="true"` itself, or pass a plain `<svg aria-hidden>`).
   * `undefined` (every existing caller) renders nothing and leaves the
   * input's padding unchanged.
   */
  leadingIcon?: React.ReactNode;
}) {
  const baseId = useId();
  const listboxId = `${baseId}-listbox`;
  const inputRef = useRef<HTMLInputElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLUListElement>(null);
  const optionRefs = useRef<Map<string, HTMLLIElement>>(new Map());

  const selectedOption = useMemo(() => options.find((o) => o.value === value) ?? null, [options, value]);

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState(selectedOption?.label ?? "");
  const [activeIndex, setActiveIndex] = useState(-1);
  const [menuRect, setMenuRect] = useState<{ top: number; left: number; width: number } | null>(null);
  const [mounted, setMounted] = useState(false);

  useEffect(() => setMounted(true), []);

  // Keep the displayed text in sync with the selected option when it
  // changes from outside (e.g. a filter reset elsewhere on the page) and
  // the popup isn't open (don't clobber what the user is mid-typing).
  useEffect(() => {
    if (!open) setQuery(selectedOption?.label ?? "");
  }, [selectedOption, open]);

  const filtered = useMemo(() => {
    // filterMode="server": `options` is already the caller's authoritative
    // result set for the current query - never re-filtered here (see the
    // prop doc above for why a client-side re-filter would be lossy).
    if (filterMode === "server") return options;
    const q = query.trim().toLowerCase();
    if (!q || (selectedOption && q === selectedOption.label.toLowerCase())) return options;
    return options.filter((o) => (o.searchText ?? `${o.label} ${o.sublabel ?? ""}`).toLowerCase().includes(q));
  }, [options, query, selectedOption, filterMode]);

  useEffect(() => {
    if (!open) return;
    if (activeIndex >= filtered.length) setActiveIndex(filtered.length > 0 ? filtered.length - 1 : -1);
  }, [filtered, open, activeIndex]);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(e: PointerEvent) {
      const target = e.target as Node;
      if (rootRef.current?.contains(target)) return;
      if (menuRef.current?.contains(target)) return;
      setOpen(false);
      setQuery(selectedOption?.label ?? "");
    }
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open, selectedOption]);

  useEffect(() => {
    if (open && activeIndex >= 0) {
      const opt = filtered[activeIndex];
      const el = opt ? optionRefs.current.get(opt.value) : undefined;
      if (el && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "nearest" });
    }
  }, [activeIndex, open, filtered]);

  // Recompute the portal's fixed position whenever it opens, and keep it
  // pinned to the input while the page scrolls/resizes (any ancestor's
  // scroll, captured - the input can be nested inside a scrollable table
  // wrapper, not just the window).
  useEffect(() => {
    if (!open) {
      setMenuRect(null);
      return;
    }
    function update() {
      const el = inputRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      setMenuRect({ top: rect.bottom + 4, left: rect.left, width: Math.max(rect.width, menuWidth ?? 0) });
    }
    update();
    window.addEventListener("scroll", update, true);
    window.addEventListener("resize", update);
    return () => {
      window.removeEventListener("scroll", update, true);
      window.removeEventListener("resize", update);
    };
  }, [open, menuWidth]);

  function selectOption(opt: ComboboxOption) {
    onChange(opt.value);
    setQuery(opt.label);
    setOpen(false);
    setActiveIndex(-1);
    inputRef.current?.focus();
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!open) {
        setOpen(true);
        return;
      }
      setActiveIndex((i) => (i + 1 >= filtered.length ? 0 : i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) {
        setOpen(true);
        return;
      }
      setActiveIndex((i) => (i - 1 < 0 ? filtered.length - 1 : i - 1));
    } else if (e.key === "Enter") {
      if (open && activeIndex >= 0 && filtered[activeIndex]) {
        e.preventDefault();
        selectOption(filtered[activeIndex]);
      } else if (allowFreeText && onFreeTextSubmit && query.trim()) {
        // No suggestion highlighted (none matched, or the caller's async
        // search hasn't resolved yet) - let a manually-typed value through
        // rather than silently discarding the keystroke. The caller
        // decides what "valid" means (e.g. an email shape check) before
        // acting on it.
        e.preventDefault();
        onFreeTextSubmit(query.trim());
        setOpen(false);
      }
    } else if (e.key === "Escape") {
      if (open) {
        e.preventDefault();
        setOpen(false);
        setQuery(selectedOption?.label ?? "");
        setActiveIndex(-1);
      }
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  }

  const activeOption = activeIndex >= 0 ? filtered[activeIndex] : undefined;
  const activeOptionId = activeOption ? `${baseId}-option-${activeOption.value}` : undefined;

  const menu =
    open && mounted && menuRect
      ? createPortal(
          <ul
            ref={menuRef}
            id={listboxId}
            role="listbox"
            aria-label={label}
            className="dt-card fixed z-(--dt-z-dropdown) max-h-72 overflow-y-auto p-1 shadow-lg"
            style={{
              top: menuRect.top,
              left: menuRect.left,
              width: menuRect.width,
              zIndex: "var(--dt-z-dropdown)",
            }}
          >
            {loading ? (
              <li className="px-2 py-1.5 text-sm" style={{ color: "var(--dt-text-muted)" }} aria-live="polite">
                Searching…
              </li>
            ) : filtered.length === 0 ? (
              <li className="px-2 py-1.5 text-sm" style={{ color: "var(--dt-text-muted)" }}>
                {emptyMessage}
              </li>
            ) : (
              filtered.map((opt, index) => (
                <li
                  key={opt.value}
                  id={`${baseId}-option-${opt.value}`}
                  role="option"
                  aria-selected={opt.value === value}
                  ref={(el) => {
                    if (el) optionRefs.current.set(opt.value, el);
                    else optionRefs.current.delete(opt.value);
                  }}
                  className="cursor-pointer rounded px-2 py-1.5 text-sm"
                  style={
                    index === activeIndex
                      ? { background: "var(--dt-pill-active-bg)", color: "var(--dt-pill-active-text)" }
                      : opt.value === value
                        ? { fontWeight: 600 }
                        : undefined
                  }
                  onMouseEnter={() => setActiveIndex(index)}
                  // mousedown (not click) + preventDefault: stops the
                  // input from blurring first, which would otherwise close
                  // the listbox and unmount this option before a click
                  // event ever fires.
                  onMouseDown={(e) => {
                    e.preventDefault();
                    selectOption(opt);
                  }}
                >
                  <div className="truncate">{opt.label}</div>
                  {opt.sublabel && (
                    <div
                      className="truncate text-xs"
                      style={index === activeIndex ? undefined : { color: "var(--dt-text-muted)" }}
                    >
                      {opt.sublabel}
                    </div>
                  )}
                </li>
              ))
            )}
          </ul>,
          document.body
        )
      : null;

  return (
    // v2.11.1 fix: this wrapper's own width classes now exactly mirror the
    // <input>'s own width classes below (`w-full ... sm:w-56`), instead of
    // the previous `sm:w-auto` (which, as a plain block element, stretches
    // to fill whatever width its caller's layout gives it - e.g. a flex-1
    // container). When this wrapper was wider than the fixed-width input
    // nested inside it, the chevron/spinner (both `absolute right-0`,
    // anchored to THIS wrapper's own right edge) rendered visibly detached
    // from the input's actual right edge, reading as an unrelated floating
    // arrow rather than part of one combobox. Matching the two widths
    // exactly guarantees the anchor always coincides with the input's real
    // edge, regardless of the caller's surrounding layout.
    <div ref={rootRef} className={`relative w-full min-w-0 max-w-full sm:w-56 ${className ?? ""}`}>
      <label htmlFor={`${baseId}-input`} className="sr-only">
        {label}
      </label>
      {leadingIcon && (
        <span
          className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-2.5"
          style={{ color: "var(--dt-text-muted)" }}
          aria-hidden="true"
        >
          {leadingIcon}
        </span>
      )}
      <input
        id={`${baseId}-input`}
        ref={inputRef}
        role="combobox"
        aria-expanded={open}
        aria-controls={listboxId}
        aria-activedescendant={activeOptionId}
        aria-autocomplete="list"
        aria-label={label}
        autoComplete="off"
        disabled={disabled}
        // `leading-10.5` is gone: it paired with the old hard-coded
        // h-10.5 to centre the text, and would fight the token-driven
        // height the moment --dt-control-height changed. A single-line
        // input centres its own text within an explicit height.
        className={`${CONTROL_HEIGHT_CLS} w-full min-w-0 rounded-md border text-sm sm:w-56 ${leadingIcon ? "pl-8" : "pl-3"} ${showDropdownIndicator ? "pr-8" : "pr-3"}`}
        style={{ borderColor: "var(--dt-border-medium)" }}
        placeholder={placeholder}
        value={query}
        onChange={(e) => {
          const next = e.target.value;
          setQuery(next);
          setOpen(true);
          setActiveIndex(0);
          onQueryChange?.(next);
        }}
        onFocus={() => {
          if (disabled) return;
          setOpen(true);
          // Standard combobox UX: focusing a filled field clears the
          // displayed label so the next keystroke starts a fresh filter
          // rather than appending to it; blurring/closing without a new
          // selection restores the real selected label (see the
          // selectedOption-sync effect above).
          setQuery("");
        }}
        onBlur={() => {
          // A blur not caused by clicking an option (that path calls
          // selectOption first, which already restores/updates query) -
          // e.g. Tab away - restores the real selected label.
          setOpen(false);
          setQuery(selectedOption?.label ?? "");
        }}
        onKeyDown={onKeyDown}
      />

      {showDropdownIndicator && loading ? (
        // v2.11.1: while a caller's async search (or initial-options
        // fetch) is genuinely in flight, the chevron is temporarily
        // replaced by the same shared spinner already used beside the
        // Impersonation target-person combobox (InlineLoader), in the
        // exact spot the chevron occupies - never both at once, so
        // nothing overlaps. The chevron reappears the instant `loading`
        // goes false (success, empty result, or error alike).
        <span className="pointer-events-none absolute inset-y-0 right-0 flex items-center pr-2.5">
          <InlineLoader label="Loading suggestions…" size="xs" visuallyHiddenLabel />
        </span>
      ) : (
        showDropdownIndicator && (
          <button
            type="button"
            tabIndex={-1}
            aria-hidden="true"
            disabled={disabled}
            className="absolute inset-y-0 right-0 flex items-center pr-2.5 disabled:cursor-not-allowed"
            style={{ color: "var(--dt-text-muted)" }}
            // mousedown+preventDefault, same reasoning as option selection
            // above: avoids the input blurring (and the popup closing)
            // before the click is handled.
            onMouseDown={(e) => {
              e.preventDefault();
              if (disabled) return;
              setOpen(true);
              inputRef.current?.focus();
            }}
          >
            <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
              <path d="M2.5 4.5L6 8L9.5 4.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        )
      )}

      {/* Screen-reader-only result count announcement on filter change. */}
      <span className="sr-only" role="status" aria-live="polite">
        {open ? `${filtered.length} result${filtered.length === 1 ? "" : "s"}` : ""}
      </span>

      {menu}
    </div>
  );
}
