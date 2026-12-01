"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { HelpFigure } from "@/lib/api";
import { AuthenticatedImage } from "../ui/AuthenticatedImage";

const MARK = "#b9341b";

function Annotated({ figure, className = "" }: { figure: HelpFigure; className?: string }) {
  return (
    <span
      className={`relative block overflow-hidden bg-white ${className}`}
      style={{ aspectRatio: `${figure.width} / ${figure.height}` }}
    >
      <AuthenticatedImage
        src={`/api/v1/help/assets/${encodeURIComponent(figure.id)}`}
        alt={figure.alt}
        className="block h-full w-full"
        fallback={<span className="block p-4 text-sm">This screenshot couldn&apos;t be loaded.</span>}
      />
      {/* Decorative: the numbered list below carries the same information. */}
      {figure.callouts.map((c) => (
        <span
          key={c.number}
          aria-hidden="true"
          data-callout={c.number}
          className="pointer-events-none absolute rounded border-2"
          style={{ left: `${c.x}%`, top: `${c.y}%`, width: `${c.width}%`, height: `${c.height}%`, borderColor: MARK }}
        >
          <span
            className="absolute flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-bold text-white ring-2 ring-white"
            // Kept inside the picture when the box touches its left or top edge.
            style={{ background: MARK, left: c.x < 3 ? 2 : -10, top: c.y < 4 ? 2 : -10 }}
          >
            {c.number}
          </span>
        </span>
      ))}
    </span>
  );
}

function Legend({ figure }: { figure: HelpFigure }) {
  if (figure.callouts.length === 0) return null;
  return (
    <ol className="mt-2 space-y-1 text-sm">
      {figure.callouts.map((c) => (
        <li key={c.number} className="flex gap-2">
          <span
            aria-hidden="true"
            className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-white"
            style={{ background: MARK }}
          >
            {c.number}
          </span>
          <span>{c.label}</span>
        </li>
      ))}
    </ol>
  );
}

/** One protected screenshot with numbered callouts. Used by the guide, the help drawer and the assistant. */
export function HelpFigureView({ figure }: { figure: HelpFigure }) {
  const [enlarged, setEnlarged] = useState(false);
  const openRef = useRef<HTMLButtonElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!enlarged) return;
    const opener = openRef.current;
    closeRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        // Close only this view, not the drawer or assistant behind it.
        e.stopPropagation();
        setEnlarged(false);
      } else if (e.key === "Tab") {
        // Close is the only control in this view.
        e.preventDefault();
        closeRef.current?.focus();
      }
    }
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      opener?.focus();
    };
  }, [enlarged]);

  return (
    <figure>
      <button
        ref={openRef}
        type="button"
        onClick={() => setEnlarged(true)}
        aria-label={`Enlarge screenshot: ${figure.caption}`}
        className="block w-full cursor-zoom-in overflow-hidden rounded-lg border focus-visible:outline-2 focus-visible:outline-offset-2"
        style={{ borderColor: "var(--dt-border-medium)" }}
      >
        <Annotated figure={figure} />
      </button>
      <figcaption className="mt-2 text-sm font-medium">{figure.caption}</figcaption>
      <Legend figure={figure} />

      {enlarged &&
        createPortal(
          <div
            role="dialog"
            aria-modal="true"
            aria-label={figure.caption}
            // Part of the assistant when opened from it, so it must not hide it.
            data-assistant=""
            className="fixed inset-0 overflow-auto p-4 sm:p-8"
            style={{ zIndex: "calc(var(--dt-z-help-drawer) + 1)", background: "rgba(15, 23, 42, 0.85)" }}
            onClick={() => setEnlarged(false)}
          >
            <div className="mx-auto w-fit max-w-full" onClick={(e) => e.stopPropagation()}>
              <div className="mb-3 flex justify-end">
                <button
                  ref={closeRef}
                  type="button"
                  onClick={() => setEnlarged(false)}
                  className="min-h-11 rounded-md bg-white px-4 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-white"
                >
                  Close
                </button>
              </div>
              {/* Scrolls on small screens instead of shrinking until unreadable. */}
              <div className="overflow-x-auto rounded-lg">
                <div style={{ width: `min(${figure.width}px, max(90vw, 720px))` }}>
                  <Annotated figure={figure} />
                </div>
              </div>
              <div className="mt-3 rounded-lg bg-white p-4">
                <p className="text-sm font-medium">{figure.caption}</p>
                <Legend figure={figure} />
              </div>
            </div>
          </div>,
          document.body,
        )}
    </figure>
  );
}
