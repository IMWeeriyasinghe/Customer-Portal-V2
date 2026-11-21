/**
 * Decides when an announcement has genuinely been seen: its card must be
 * at least half on screen, in a visible (not backgrounded) tab, for a
 * continuous dwell time. Merely rendering a card - off screen, inside a
 * collapsed section, or in a hidden tab - never counts. Seen ids are
 * batched and flushed together. Pure logic + a thin IntersectionObserver
 * wrapper, so the timing is unit-testable without a browser.
 */
export const SEEN_RATIO = 0.5;
export const SEEN_DWELL_MS = 1000;
export const FLUSH_DELAY_MS = 1500;

type Timer = ReturnType<typeof setTimeout>;

export interface ReadTrackerDeps {
  setTimeout: (fn: () => void, ms: number) => Timer;
  clearTimeout: (t: Timer) => void;
  isPageVisible: () => boolean;
}

export class ReadTracker {
  private dwell = new Map<string, Timer>();
  private pending = new Set<string>();
  private done = new Set<string>();
  private flushTimer: Timer | null = null;

  constructor(
    private onFlush: (ids: string[]) => void = () => {},
    private readonly deps: ReadTrackerDeps = {
      setTimeout: (fn, ms) => setTimeout(fn, ms),
      clearTimeout: (t) => clearTimeout(t),
      isPageVisible: () => typeof document === "undefined" || document.visibilityState === "visible",
    },
  ) {}

  /** Replace the flush handler (e.g. when the acknowledge callback changes). */
  setHandler(onFlush: (ids: string[]) => void): void {
    this.onFlush = onFlush;
  }

  /** Call with the card's current visible ratio whenever it changes. */
  observe(id: string, ratio: number): void {
    if (this.done.has(id)) return;
    const visible = ratio >= SEEN_RATIO && this.deps.isPageVisible();
    const running = this.dwell.get(id);
    if (visible && !running) {
      this.dwell.set(
        id,
        this.deps.setTimeout(() => {
          this.dwell.delete(id);
          if (!this.deps.isPageVisible()) return;
          this.done.add(id);
          this.pending.add(id);
          this.scheduleFlush();
        }, SEEN_DWELL_MS),
      );
    } else if (!visible && running) {
      this.deps.clearTimeout(running);
      this.dwell.delete(id);
    }
  }

  /** The tab was hidden: any card part-way through its dwell time starts again. */
  pageHidden(): void {
    for (const t of this.dwell.values()) this.deps.clearTimeout(t);
    this.dwell.clear();
  }

  flush(): void {
    if (this.flushTimer) {
      this.deps.clearTimeout(this.flushTimer);
      this.flushTimer = null;
    }
    if (this.pending.size === 0) return;
    const ids = [...this.pending];
    this.pending.clear();
    this.onFlush(ids);
  }

  dispose(): void {
    this.pageHidden();
    this.flush();
  }

  private scheduleFlush(): void {
    if (this.flushTimer) return;
    this.flushTimer = this.deps.setTimeout(() => {
      this.flushTimer = null;
      this.flush();
    }, FLUSH_DELAY_MS);
  }
}
