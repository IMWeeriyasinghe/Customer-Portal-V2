"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";

export interface ComboboxOption {
  value: string;
  label: string;
}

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
 */
export function Combobox({
  label,
  value,
  onChange,
  options,
  placeholder,
  emptyMessage = "No matches",
  className,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: ComboboxOption[];
  placeholder?: string;
  emptyMessage?: string;
  className?: string;
}) {
  const baseId = useId();
  const listboxId = `${baseId}-listbox`;
  const inputRef = useRef<HTMLInputElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const optionRefs = useRef<Map<string, HTMLLIElement>>(new Map());

  const selectedOption = useMemo(() => options.find((o) => o.value === value) ?? null, [options, value]);

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState(selectedOption?.label ?? "");
  const [activeIndex, setActiveIndex] = useState(-1);

  // Keep the displayed text in sync with the selected option when it
  // changes from outside (e.g. a filter reset elsewhere on the page) and
  // the popup isn't open (don't clobber what the user is mid-typing).
  useEffect(() => {
    if (!open) setQuery(selectedOption?.label ?? "");
  }, [selectedOption, open]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q || (selectedOption && q === selectedOption.label.toLowerCase())) return options;
    return options.filter((o) => o.label.toLowerCase().includes(q));
  }, [options, query, selectedOption]);

  useEffect(() => {
    if (!open) return;
    if (activeIndex >= filtered.length) setActiveIndex(filtered.length > 0 ? filtered.length - 1 : -1);
  }, [filtered, open, activeIndex]);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(e: PointerEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
        setQuery(selectedOption?.label ?? "");
      }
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

  return (
    <div ref={rootRef} className={`relative w-full min-w-0 max-w-full sm:w-auto ${className ?? ""}`}>
      <label htmlFor={`${baseId}-input`} className="sr-only">
        {label}
      </label>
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
        className="w-full min-w-0 rounded-md border px-2 py-1 text-sm sm:w-48"
        style={{ borderColor: "var(--dt-border-medium)" }}
        placeholder={placeholder}
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setOpen(true);
          setActiveIndex(0);
        }}
        onFocus={() => {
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

      {/* Screen-reader-only result count announcement on filter change. */}
      <span className="sr-only" role="status" aria-live="polite">
        {open ? `${filtered.length} result${filtered.length === 1 ? "" : "s"}` : ""}
      </span>

      {open && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label={label}
          className="dt-card absolute z-[var(--dt-z-dropdown)] mt-1 max-h-64 w-full min-w-[12rem] overflow-y-auto p-1 shadow-lg"
          style={{ zIndex: "var(--dt-z-dropdown)" }}
        >
          {filtered.length === 0 ? (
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
                {opt.label}
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}
