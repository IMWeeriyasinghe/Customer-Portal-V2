import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HelpCentre } from "../components/help/HelpCentre";
import { HelpLink } from "../components/help/HelpLink";
import { HelpDrawerProvider, useHelpDrawer } from "../lib/help/HelpDrawerContext";
import { api, ApiError, type HelpArticle, type HelpHome, type Me } from "../lib/api";

const router = { push: vi.fn(), replace: vi.fn() };
const headers = { Authorization: "test" };
const refetchMe = vi.fn();
let params = new URLSearchParams();
let me: Me;

vi.mock("next/navigation", () => ({ useRouter: () => router, useSearchParams: () => params }));
vi.mock("../lib/AuthContext", () => ({ useAuthContext: () => ({ headers, viewAsKey: null }) }));
const replay = vi.fn();
let launchable: string[] = [];
vi.mock("../lib/tours/TourRuntimeContext", () => ({
  useTourRuntime: () => ({ canLaunchTour: (id: string) => launchable.includes(id), replay }),
}));
vi.mock("../lib/MeContext", () => ({ useMe: () => ({ me, refetchMe }) }));

const home: HelpHome = {
  access: "a1",
  features: [],
  categories: [
    {
      id: "leave", label: "Leave",
      articles: [{ id: "leave", title: "Use the Leave page", summary: "Review leave.", popular: true, workflow: false, introduced_in: "" }],
    },
  ],
};

function article(over: Partial<HelpArticle> = {}): HelpArticle {
  return {
    access: "a1", id: "leave", title: "Use the Leave page", summary: "Review leave.", category: "leave",
    category_label: "Leave", related: [], previous: null, next: null, introduced_in: "", tour_ids: [],
    destinations: [{ id: "leave", name: "Leave", description: "", module: "Leave", href: "/leave" }],
    blocks: [
      {
        id: "steps", kind: "steps", heading: "Review leave", paragraphs: [], steps: ["Open Leave <b>now</b>."],
        controls: [], entries: [], figure: null, stages: [],
      },
    ],
    ...over,
  };
}

function person(permissions: string[]): Me {
  return {
    user_id: "u1", email: "x", roles: [], permissions, client_relationships: [], client_services: {},
  } as unknown as Me;
}

describe("HelpCentre", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    launchable = [];
    replay.mockReset();
    router.push.mockReset();
    router.replace.mockReset();
    params = new URLSearchParams();
    me = person([]);
    window.location.hash = "";
    vi.spyOn(api, "getHelpHome").mockResolvedValue(home);
    vi.spyOn(api, "getHelpArticle").mockResolvedValue(article());
  });

  it("shows popular topics without loading any article", async () => {
    render(<HelpCentre />);
    expect(await screen.findByRole("region", { name: "Popular topics" })).toBeInTheDocument();
    expect(api.getHelpArticle).not.toHaveBeenCalled();
  });

  it("lists the newest features first and opens the assistant on request", async () => {
    const topic = (id: string, introduced_in: string) => ({
      id, title: id, summary: "", popular: false, workflow: false, introduced_in,
    });
    vi.spyOn(api, "getHelpHome").mockResolvedValue({
      ...home, categories: [{ id: "x", label: "X", articles: [topic("older", "2.9.0"), topic("newer", "2.26.0"), topic("undated", "")] }],
    });
    function Requests() {
      return <output>{useHelpDrawer().assistantRequests}</output>;
    }
    render(<HelpDrawerProvider><HelpCentre /><Requests /></HelpDrawerProvider>);
    const recent = await screen.findByRole("region", { name: "Recently added" });
    expect(within(recent).getAllByRole("link").map((a) => a.textContent)).toEqual(["newer", "older"]);
    expect(screen.getByText("0", { selector: "output" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ask a question" }));
    expect(screen.getByText("1", { selector: "output" })).toBeInTheDocument();
  });

  it("offers a tour only when this person can run it, and links to What's New", async () => {
    params = new URLSearchParams("article=leave");
    vi.spyOn(api, "getHelpArticle").mockResolvedValue(article({ tour_ids: ["blocked", "allowed"], introduced_in: "2.26.0" }));
    const view = render(<HelpCentre />);
    expect(await screen.findByRole("link", { name: "See What's New" })).toHaveAttribute("href", "/whats-new");
    expect(screen.queryByRole("button", { name: "Take the guided tour" })).toBeNull();
    view.unmount();

    launchable = ["allowed"];
    render(<HelpCentre />);
    await userEvent.click(await screen.findByRole("button", { name: "Take the guided tour" }));
    expect(replay).toHaveBeenCalledWith("allowed");
  });

  it("opens contextual help for one article, and shows nothing outside the portal", async () => {
    function Opened() {
      return <output>{useHelpDrawer().openSectionId}</output>;
    }
    render(<HelpDrawerProvider><HelpLink article="leave-balances" about="Leave balances" /><Opened /></HelpDrawerProvider>);
    await userEvent.click(screen.getByRole("button", { name: "How does this work? Leave balances" }));
    expect(screen.getByText("leave-balances")).toBeInTheDocument();
    const { container } = render(<HelpLink article="leave" about="Leave" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("redirects both old link formats", async () => {
    params = new URLSearchParams("section=entra-match");
    const view = render(<HelpCentre />);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/help?article=entra-match"));
    view.unmount();

    params = new URLSearchParams();
    window.location.hash = "#help-section-leave";
    render(<HelpCentre />);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/help?article=leave"));
  });

  it("renders steps as plain text and rechecks access before opening the feature", async () => {
    params = new URLSearchParams("article=leave");
    const resolve = vi.spyOn(api, "resolveHelpDestination").mockResolvedValue({ access: "a1", id: "leave", href: "/leave" });
    const { container } = render(<HelpCentre />);
    expect(await screen.findByText("Open Leave <b>now</b>.")).toBeInTheDocument();
    expect(container.querySelector("article b")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Open Leave" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/leave"));
    expect(resolve).toHaveBeenCalledTimes(1);
  });

  it("shows one neutral message for a missing or restricted article, and a retry for other errors", async () => {
    params = new URLSearchParams("article=leave");
    vi.mocked(api.getHelpArticle).mockRejectedValueOnce(new ApiError(404, "Not found"));
    const view = render(<HelpCentre />);
    expect(await screen.findByText("This article isn't available")).toBeInTheDocument();
    view.unmount();

    vi.mocked(api.getHelpArticle).mockRejectedValueOnce(new ApiError(500, "x"));
    render(<HelpCentre />);
    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Open Leave <b>now</b>.")).toBeInTheDocument();
  });

  it("removes content as soon as access changes, before anything new loads", async () => {
    params = new URLSearchParams("article=leave");
    me = person(["secret.view"]);
    const view = render(<HelpCentre />);
    await screen.findByText("Open Leave <b>now</b>.");

    vi.mocked(api.getHelpHome).mockReturnValue(new Promise(() => {}));
    vi.mocked(api.getHelpArticle).mockReturnValue(new Promise(() => {}));
    me = person([]);
    view.rerender(<HelpCentre />);
    expect(screen.queryByText("Open Leave <b>now</b>.")).not.toBeInTheDocument();
    expect(screen.queryByText("Use the Leave page")).not.toBeInTheDocument();
  });

  it("drops an article that can no longer be confirmed when the window regains focus", async () => {
    params = new URLSearchParams("article=leave");
    render(<HelpCentre />);
    await screen.findByText("Open Leave <b>now</b>.");
    vi.mocked(api.getHelpArticle).mockRejectedValue(new ApiError(404, "Not found"));
    await act(async () => {
      window.dispatchEvent(new Event("focus"));
    });
    expect(await screen.findByText("This article isn't available")).toBeInTheDocument();
    expect(screen.queryByText("Open Leave <b>now</b>.")).not.toBeInTheDocument();
  });

  it("searches on the server and links to the matching section", async () => {
    const search = vi.spyOn(api, "searchHelp").mockResolvedValue({
      access: "a1",
      results: [
        { article_id: "leave", title: "Use the Leave page", category_label: "Leave", block_id: "exports", snippet: "Export", destinations: [] },
      ],
    });
    render(<HelpCentre />);
    await userEvent.type(await screen.findByLabelText("Search the user guide"), "export");
    expect(await screen.findByText("1 result")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Export/ })).toHaveAttribute("href", "/help?article=leave#exports");
    expect(search).toHaveBeenCalledWith(headers, "export", expect.anything());
  });
});
