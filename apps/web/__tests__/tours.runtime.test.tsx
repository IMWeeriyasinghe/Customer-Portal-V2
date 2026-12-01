import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, type HelpTours, type Me } from "../lib/api";
import { toTourDefinitions } from "../lib/tours/fromApi";
import { TourRuntimeProvider, useTourRuntime } from "../lib/tours/TourRuntimeContext";

const router = { push: vi.fn() };
const headers = { Authorization: "test" };
const params = new URLSearchParams();
const refetchMe = vi.fn();
let me: Me;

vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => "/", useSearchParams: () => params }));
vi.mock("../lib/AuthContext", () => ({ useAuthContext: () => ({ headers, viewAsKey: null }) }));
vi.mock("../lib/MeContext", () => ({ useMe: () => ({ me, refetchMe }) }));

const step = { id: "s1", target: "nav-management", heading: "Restricted", body: "b", route: "", placement: "auto" as const, article_id: "" };
const OLD = "release-2.10.0-team-visibility";
const tours: HelpTours = {
  access: "a1",
  tours: [{ tour_id: OLD, title: "Old tour", type: "release", category: "whats-new", listed: false, steps: [step] }],
};

let userNumber = 0;
function person(permissions: string[]): Me {
  return {
    user_id: `tour-user-${userNumber}`, email: "x", roles: [], permissions, client_relationships: [], client_services: {},
  } as unknown as Me;
}

function Probe() {
  const { eligibleTours, activeTour, canLaunchTour, replay } = useTourRuntime();
  return (
    <div>
      <p>portal content</p>
      <p>listed {eligibleTours.length}</p>
      <p>active {activeTour?.steps[0].heading ?? "none"}</p>
      <p>{canLaunchTour(OLD) ? "can replay" : "cannot replay"}</p>
      <button type="button" onClick={() => replay(OLD)}>
        replay
      </button>
    </div>
  );
}

function tree() {
  return (
    <TourRuntimeProvider>
      <Probe />
    </TourRuntimeProvider>
  );
}

describe("tours from the API", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    userNumber += 1;
    me = person(["access_lookup.view"]);
    vi.spyOn(api, "listMyTourStates").mockResolvedValue([]);
    vi.spyOn(api, "updateMyTourState").mockResolvedValue({} as never);
    vi.spyOn(api, "getHelpTours").mockResolvedValue(tours);
  });

  it("can replay an older tour without listing or offering it", async () => {
    render(tree());
    expect(await screen.findByText("can replay")).toBeInTheDocument();
    expect(screen.getByText("listed 0")).toBeInTheDocument();
    expect(screen.getByText("active none")).toBeInTheDocument();
    act(() => screen.getByRole("button", { name: "replay" }).click());
    expect(screen.getByText("active Restricted")).toBeInTheDocument();
  });

  it("shows the portal with no tours when they cannot be loaded", async () => {
    vi.mocked(api.getHelpTours).mockRejectedValue(new ApiError(500, "x"));
    render(tree());
    await waitFor(() => expect(api.getHelpTours).toHaveBeenCalled());
    expect(screen.getByText("portal content")).toBeInTheDocument();
    expect(screen.getByText("cannot replay")).toBeInTheDocument();
  });

  it("removes a running tour as soon as access changes", async () => {
    const view = render(tree());
    await screen.findByText("can replay");
    act(() => screen.getByRole("button", { name: "replay" }).click());
    expect(screen.getByText("active Restricted")).toBeInTheDocument();
    vi.mocked(api.getHelpTours).mockReturnValue(new Promise(() => {}));
    me = person([]);
    view.rerender(tree());
    expect(screen.getByText("active none")).toBeInTheDocument();
    expect(screen.getByText("cannot replay")).toBeInTheDocument();
  });

  it("drops non-portal routes and empty article links", () => {
    const [tour] = toTourDefinitions({
      ...tours,
      tours: [{ ...tours.tours[0], steps: [{ ...step, route: "//evil.example" }, { ...step, id: "s2", route: "/leave", article_id: "leave" }] }],
    });
    expect(tour.steps[0]).not.toHaveProperty("route");
    expect(tour.steps[0]).not.toHaveProperty("learnMoreSectionId");
    expect(tour.steps[1]).toMatchObject({ route: "/leave", learnMoreSectionId: "leave" });
  });
});
