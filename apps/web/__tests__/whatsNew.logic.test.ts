import { describe, it, expect, vi } from "vitest";
import type { Me, WhatsNewFeature, WhatsNewRelease, WhatsNewResponse } from "@/lib/api";
import { formatReleaseDate, highlightSegments, newForYou, resolveFeatureActions, searchFeatures, splitReleases } from "@/lib/whatsNew/actions";
import { FLUSH_DELAY_MS, ReadTracker, SEEN_DWELL_MS } from "@/lib/whatsNew/readTracker";
import { applyAcknowledged, whatsNewKey } from "@/lib/whatsNew/useWhatsNew";
import { canLaunchTour } from "@/lib/tours/predicate";
import { ALL_TOURS } from "@/lib/tours/definitions";

function feature(overrides: Partial<WhatsNewFeature> = {}): WhatsNewFeature {
  return {
    id: "wn-1.0.0-x",
    title: "X",
    description: "d",
    category: "help",
    icon: "sparkle",
    route: null,
    tour_id: null,
    doc_section_id: null,
    is_read: false,
    is_new: true,
    ...overrides,
  };
}

function release(version: string, features: WhatsNewFeature[]): WhatsNewRelease {
  return { id: version, version, title: version, summary: "", released_on: null, features };
}

function me(overrides: Partial<Me> = {}): Me {
  return {
    user_id: "u1",
    email: "p@example.com",
    display_name: "P",
    is_portal_admin: false,
    client_relationships: [],
    visible_client_count: 0,
    represented_client_count: 0,
    visible_employee_count: 0,
    client_scope_kind: "client",
    is_business_partner: false,
    viewing_as: null,
    permissions: [],
    ...overrides,
  };
}

describe("resolveFeatureActions", () => {
  const docs = new Set(["leave"]);

  it("shows Show me only when the tour can be launched", () => {
    const f = feature({ tour_id: "t1", route: "/x" });
    // 2.24.0: Open is offered alongside Show me, so results can go straight to the feature.
    expect(resolveFeatureActions(f, () => true, docs)).toEqual({ showMeTourId: "t1", learnMoreSectionId: null, openRoute: "/x" });
    // Not launchable: no broken Show me; the page link is offered instead.
    expect(resolveFeatureActions(f, () => false, docs)).toEqual({ showMeTourId: null, learnMoreSectionId: null, openRoute: "/x" });
  });

  it("hides Learn more for a Help section the viewer can't see", () => {
    expect(resolveFeatureActions(feature({ doc_section_id: "leave" }), () => false, docs).learnMoreSectionId).toBe("leave");
    expect(resolveFeatureActions(feature({ doc_section_id: "entra-match" }), () => false, docs).learnMoreSectionId).toBeNull();
  });

  it("never offers an absolute, protocol-relative or same-page route", () => {
    expect(resolveFeatureActions(feature({ route: "https://evil.example" }), () => false, docs).openRoute).toBeNull();
    expect(resolveFeatureActions(feature({ route: "//evil.example" }), () => false, docs).openRoute).toBeNull();
    expect(resolveFeatureActions(feature({ route: "/whats-new" }), () => false, docs).openRoute).toBeNull();
  });

  it("offers no actions at all when none apply", () => {
    expect(resolveFeatureActions(feature(), () => true, docs)).toEqual({ showMeTourId: null, learnMoreSectionId: null, openRoute: null });
  });
});

describe("release helpers", () => {
  it("features the first (newest visible) release and keeps the rest in order", () => {
    const rs = [release("2.0.0", [feature()]), release("1.1.0", [feature()]), release("1.0.0", [feature()])];
    const { featured, previous } = splitReleases(rs);
    expect(featured?.version).toBe("2.0.0");
    expect(previous.map((r) => r.version)).toEqual(["1.1.0", "1.0.0"]);
    expect(splitReleases([]).featured).toBeNull();
  });

  it("formats a recorded date and never invents one", () => {
    expect(formatReleaseDate("2026-11-18")).toBe("18 November 2026");
    expect(formatReleaseDate(null)).toBeNull();
    expect(formatReleaseDate("not-a-date")).toBeNull();
  });

  it("applyAcknowledged clears only the given ids and recounts", () => {
    const data: WhatsNewResponse = {
      releases: [release("1.0.0", [feature({ id: "a" }), feature({ id: "b" })])],
      unread_count: 2,
      read_only: false,
    };
    const next = applyAcknowledged(data, new Set(["a"]));
    expect(next.unread_count).toBe(1);
    expect(next.releases[0].features.map((f) => [f.id, f.is_new, f.is_read])).toEqual([
      ["a", false, true],
      ["b", true, false],
    ]);
  });
});

describe("whatsNewKey", () => {
  it("changes when effective access changes, so a stale list is never reused", () => {
    const base = whatsNewKey(me());
    expect(whatsNewKey(me({ permissions: ["merchandise_catalogue.view"] }))).not.toBe(base);
    expect(whatsNewKey(me({ client_services: { merchandise: ["c1"] } }))).not.toBe(base);
    expect(
      whatsNewKey(me({ client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_USER", manager_scope: null }] })),
    ).not.toBe(base);
    expect(
      whatsNewKey(
        me({
          viewing_as: {
            session_id: "s1",
            actor_email: "a",
            actor_display_name: "A",
            target_email: "t",
            target_display_name: "T",
            expires_at: "",
            is_prospective: false,
          },
        }),
      ),
    ).not.toBe(base);
    expect(whatsNewKey(me())).toBe(base);
  });
});

describe("canLaunchTour", () => {
  const tour = (id: string) => ALL_TOURS.find((t) => t.tour_id === id)!;

  it("lets an eligible viewer replay an aged-out release tour", () => {
    const admin = me({ permissions: ["portal_invitations.manage"] });
    expect(canLaunchTour(admin, tour("release-2.13.0-entra-directory-match"))).toBe(true);
  });

  it("refuses a tour the viewer isn't eligible for", () => {
    expect(canLaunchTour(me(), tour("release-2.13.0-entra-directory-match"))).toBe(false);
    expect(canLaunchTour(me(), tour("release-2.10.0-team-visibility"))).toBe(false);
    expect(canLaunchTour(null, tour("release-2.10.0-team-visibility"))).toBe(false);
  });

  it("allows the general tour for everyone signed in", () => {
    expect(canLaunchTour(me(), tour("release-2.14.0-product-tours-help"))).toBe(true);
  });
});

describe("ReadTracker", () => {
  function setup(visible = { value: true }) {
    vi.useFakeTimers();
    const flushed: string[][] = [];
    const tracker = new ReadTracker((ids) => flushed.push(ids), {
      setTimeout: (fn, ms) => setTimeout(fn, ms),
      clearTimeout: (t) => clearTimeout(t),
      isPageVisible: () => visible.value,
    });
    return { tracker, flushed, visible };
  }

  it("acknowledges only after the card is half visible for the dwell time, batched", () => {
    const { tracker, flushed } = setup();
    tracker.observe("a", 0.6);
    tracker.observe("b", 0.9);
    vi.advanceTimersByTime(SEEN_DWELL_MS - 1);
    expect(flushed).toEqual([]);
    vi.advanceTimersByTime(1 + FLUSH_DELAY_MS);
    expect(flushed).toEqual([["a", "b"]]);
    vi.useRealTimers();
  });

  it("never counts a card that is rendered but mostly off screen", () => {
    const { tracker, flushed } = setup();
    tracker.observe("a", 0.2);
    vi.advanceTimersByTime(10_000);
    expect(flushed).toEqual([]);
    vi.useRealTimers();
  });

  it("restarts the dwell when the card scrolls away early", () => {
    const { tracker, flushed } = setup();
    tracker.observe("a", 1);
    vi.advanceTimersByTime(SEEN_DWELL_MS / 2);
    tracker.observe("a", 0);
    vi.advanceTimersByTime(10_000);
    expect(flushed).toEqual([]);
    vi.useRealTimers();
  });

  it("does not count time in a hidden tab", () => {
    const visible = { value: false };
    const { tracker, flushed } = setup(visible);
    tracker.observe("a", 1);
    vi.advanceTimersByTime(10_000);
    expect(flushed).toEqual([]);
    visible.value = true;
    tracker.observe("a", 1);
    tracker.pageHidden();
    vi.advanceTimersByTime(10_000);
    expect(flushed).toEqual([]);
    vi.useRealTimers();
  });

  it("reports each announcement once and flushes pending ids on dispose", () => {
    const { tracker, flushed } = setup();
    tracker.observe("a", 1);
    vi.advanceTimersByTime(SEEN_DWELL_MS);
    tracker.dispose();
    tracker.observe("a", 1);
    vi.advanceTimersByTime(10_000);
    expect(flushed).toEqual([["a"]]);
    vi.useRealTimers();
  });
});

describe("New for You and search helpers (2.24.0)", () => {
  const rel = (version: string, title: string, summary: string, features: WhatsNewFeature[]): WhatsNewRelease => ({
    id: version,
    version,
    title,
    summary,
    released_on: null,
    features,
  });
  const data = [
    rel("2.24.0", "Search What's New", "Find any update", [feature({ id: "s", title: "Search updates", category: "help", is_new: true })]),
    rel("2.20.0", "Branded Merchandise", "Photos and sizes", [
      feature({ id: "m", title: "Branded catalogue", description: "Choose sizes and colours", category: "client-services", is_new: false }),
    ]),
    rel("2.15.0", "Clearer leave balances", "Hours", [feature({ id: "l", title: "Accrued leave", category: "leave", is_new: true })]),
  ];

  it("New for You lists unread items newest first, and keeps items read during this visit", () => {
    expect(newForYou(data).map((i) => i.feature.id)).toEqual(["s", "l"]);
    const read = data.map((r) => ({ ...r, features: r.features.map((f) => (f.id === "s" ? { ...f, is_new: false, just_read: true } : f)) }));
    expect(newForYou(read).map((i) => i.feature.id)).toEqual(["s", "l"]);
  });

  it("searches title, description, category, release title/summary and version, case-insensitively", () => {
    const ids = (q: string) => searchFeatures(data, q).map((i) => i.feature.id);
    expect(ids("BRANDED")).toEqual(["m"]);
    expect(ids("colours")).toEqual(["m"]);
    expect(ids("client services")).toEqual(["m"]);
    expect(ids("leave")).toEqual(["l"]);
    expect(ids("photos")).toEqual(["m"]);
    expect(ids("2.15")).toEqual(["l"]);
    expect(ids("v2.24.0")).toEqual(["s"]);
    expect(ids("update")).toEqual(["s"]);
    expect(ids("nothing-like-this")).toEqual([]);
    expect(ids("   ")).toEqual([]);
  });

  it("returns matches newest first and requires every term", () => {
    expect(searchFeatures(data, "a").map((i) => i.release.version)).toEqual(["2.24.0", "2.20.0", "2.15.0"]);
    expect(searchFeatures(data, "branded leave")).toEqual([]);
  });

  it("highlights matches case-insensitively and treats regex characters literally", () => {
    expect(highlightSegments("Branded catalogue", "BRAND")).toEqual([
      { text: "Brand", match: true },
      { text: "ed catalogue", match: false },
    ]);
    expect(highlightSegments("v2.20.0 (beta)", "(beta)").filter((s) => s.match)).toEqual([{ text: "(beta)", match: true }]);
  });
});
