import "@testing-library/jest-dom/vitest";

// jsdom does not implement matchMedia - stub it as "never matches" (i.e.
// desktop layout) by default so components using useIsMobile() render
// deterministically in tests; individual tests can override
// window.matchMedia if they need to simulate a narrow viewport.
if (typeof window !== "undefined" && !window.matchMedia) {
  window.matchMedia = (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  }) as unknown as MediaQueryList;
}

// jsdom does not implement IntersectionObserver either (used by the Admin
// section-nav scroll-spy) - a no-op stub is enough for components that
// only need it to exist and be observe/disconnect-able.
if (typeof window !== "undefined" && !window.IntersectionObserver) {
  class NoOpIntersectionObserver implements IntersectionObserver {
    readonly root: Element | Document | null = null;
    readonly rootMargin: string = "";
    readonly thresholds: ReadonlyArray<number> = [];
    observe() {}
    unobserve() {}
    disconnect() {}
    takeRecords(): IntersectionObserverEntry[] {
      return [];
    }
  }
  window.IntersectionObserver = NoOpIntersectionObserver as unknown as typeof IntersectionObserver;
}
