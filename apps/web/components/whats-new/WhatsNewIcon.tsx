"use client";

/**
 * Inline icons for What's New cards - no image assets, so nothing can fail
 * to load. An unknown icon key falls back to the sparkle rather than
 * rendering nothing.
 */
const PATHS: Record<string, string> = {
  sparkle: "M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z",
  shirt: "M8 3l-5 3 2 4 2-1v12h10V9l2 1 2-4-5-3a3 3 0 0 1-8 0z",
  catalogue: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  form: "M6 3h12v18H6zM9 7h6M9 11h6M9 15h4",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  gift: "M3 9h18v4H3zM5 13h14v8H5zM12 9v12M12 9c-2-4-6-4-6-1s6 1 6 1zm0 0c2-4 6-4 6-1s-6 1-6 1z",
  list: "M8 6h13M8 12h13M8 18h13M3 6h1M3 12h1M3 18h1",
  document: "M6 2h8l4 4v16H6zM14 2v4h4M9 12h6M9 16h6",
  upload: "M12 16V4M7 9l5-5 5 5M4 20h16",
  calendar: "M4 5h16v16H4zM4 9h16M8 3v4M16 3v4",
  compass: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zm3.5-12.5L13.5 13.5 8.5 15.5l2-5z",
  "badge-check": "M12 2l2.4 2.1 3.2-.3.6 3.1 2.7 1.7-1.4 2.9 1.4 2.9-2.7 1.7-.6 3.1-3.2-.3L12 22l-2.4-2.1-3.2.3-.6-3.1-2.7-1.7 1.4-2.9-1.4-2.9 2.7-1.7.6-3.1 3.2.3zM8.5 12l2.5 2.5 4.5-5",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5",
  users: "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21v-1a6 6 0 0 1 12 0v1M16 3.5a4 4 0 0 1 0 7M22 21v-1a6 6 0 0 0-4-5.6",
};

export function WhatsNewIcon({ name, size = 22 }: { name: string; size?: number }) {
  const d = PATHS[name] ?? PATHS.sparkle;
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={d} />
    </svg>
  );
}
