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
