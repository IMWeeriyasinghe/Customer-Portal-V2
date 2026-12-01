import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { accessIdentity } from "../lib/help/access";
import { AssistantPanel } from "../components/assistant/AssistantPanel";
import { api, ApiError, type AssistantReply, type Me } from "../lib/api";
import { contextFeatureIds, isPortalPath } from "../lib/help/context";

const push = vi.fn();
const replay = vi.fn();
const refetchMe = vi.fn();
const headers = { Authorization: "test" };
const router = { push };
const searchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/leave",
  useSearchParams: () => searchParams,
}));
vi.mock("../lib/AuthContext", () => ({ useAuthContext: () => ({ headers, viewAsKey: null }) }));
vi.mock("../lib/MeContext", () => ({ useMe: () => ({ me: null, refetchMe }) }));
vi.mock("../lib/useIsMobile", () => ({ useIsMobile: () => false }));
vi.mock("../lib/tours/TourRuntimeContext", () => ({ useTourRuntime: () => ({ activeTour: null, canLaunchTour: (id: string) => id === "tour-ok", replay }) }));

const leave = { id: "leave", name: "Leave", description: "Leave info", module: "Leave", href: "/leave" };

function answer(over: Partial<AssistantReply> = {}): AssistantReply {
  return {
    access: "a1", kind: "answer", text: "Here is how.", article_id: "leave-balances",
    article_title: "Understanding leave balances", block_id: "", steps: ["Open Leave."], notes: [],
    figure: null, destinations: [leave], choices: [], features: [], follow_ups: [], tour_ids: [],
    navigate_to: "", ...over,
  };
}

function open(props: Partial<React.ComponentProps<typeof AssistantPanel>> = {}) {
  return render(<AssistantPanel visible onMinimise={() => {}} onClose={() => {}} {...props} />);
}

async function askQuestion(text: string) {
  await userEvent.type(screen.getByLabelText("Ask a question"), `${text}{Enter}`);
}

describe("AssistantPanel", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    push.mockReset();
    refetchMe.mockReset();
    vi.spyOn(api, "suggestAssistantQuestions").mockResolvedValue({
      access: "a1", welcome: "Hi!", suggestions: ["How do I check leave?"],
    });
    vi.spyOn(api, "resolveHelpDestination").mockResolvedValue({ access: "a1", id: "leave", href: "/leave" });
  });

  it("answers with steps, a guide link and an open button, without redirecting", async () => {
    const ask = vi.spyOn(api, "askAssistant").mockResolvedValue(answer());
    open();
    await userEvent.click(await screen.findByRole("button", { name: "How do I check leave?" }));
    expect(await screen.findByText("Open Leave.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /View full guide/ })).toHaveAttribute("href", "/help?article=leave-balances");
    expect(ask.mock.calls[0][1]).toMatchObject({ context_feature_ids: ["leave"], previous_article_id: "" });
    expect(push).not.toHaveBeenCalled();
  });

  it.each([401, 403])("erases earlier answers when a recheck returns %i", async (status) => {
    vi.spyOn(api, "askAssistant").mockResolvedValue(answer({ text: "Earlier answer" }));
    open();
    await askQuestion("leave");
    expect(await screen.findByText("Earlier answer")).toBeInTheDocument();
    vi.spyOn(api, "suggestAssistantQuestions").mockRejectedValue(new ApiError(status, "Account is deactivated"));
    window.dispatchEvent(new Event("focus"));
    await waitFor(() => expect(screen.queryByText("Earlier answer")).toBeNull());
    expect(refetchMe).toHaveBeenCalled();
  });

  it("erases earlier answers when a new question is refused", async () => {
    vi.spyOn(api, "askAssistant")
      .mockResolvedValueOnce(answer({ text: "Earlier answer" }))
      .mockRejectedValueOnce(new ApiError(401, "Account is deactivated"));
    open();
    await askQuestion("leave");
    await screen.findByText("Earlier answer");
    await askQuestion("again");
    await waitFor(() => expect(screen.queryByText("Earlier answer")).toBeNull());
    expect(screen.queryByText(/couldn't get an answer/)).toBeNull();
  });

  it("keeps the conversation and explains when there are too many questions", async () => {
    vi.spyOn(api, "askAssistant")
      .mockResolvedValueOnce(answer({ text: "Earlier answer" }))
      .mockRejectedValueOnce(new ApiError(429, "Too many questions"));
    open();
    await askQuestion("leave");
    await screen.findByText("Earlier answer");
    await askQuestion("again");
    expect(await screen.findByText(/asked a lot of questions/)).toBeInTheDocument();
    expect(screen.getByText("Earlier answer")).toBeInTheDocument();
  });

  it("offers only a tour this person can run, and minimises to show it", async () => {
    vi.spyOn(api, "askAssistant").mockResolvedValue(answer({ tour_ids: ["tour-no", "tour-ok"] }));
    const onMinimise = vi.fn();
    open({ onMinimise });
    await askQuestion("leave");
    await userEvent.click(await screen.findByRole("button", { name: "Take the guided tour" }));
    expect(onMinimise).toHaveBeenCalled();
    expect(replay).toHaveBeenCalledWith("tour-ok");
  });

  it("rechecks access before opening a page and sends the previous article on a follow-up", async () => {
    const ask = vi.spyOn(api, "askAssistant")
      .mockResolvedValueOnce(answer())
      .mockResolvedValueOnce(answer({ kind: "navigate", navigate_to: "leave" }));
    open();
    await askQuestion("leave");
    await screen.findByText("Open Leave.");
    await askQuestion("show me");
    await waitFor(() => expect(push).toHaveBeenCalledWith("/leave"));
    expect(api.resolveHelpDestination).toHaveBeenCalledTimes(1);
    expect(ask.mock.calls[1][1].previous_article_id).toBe("leave-balances");
  });

  it("never navigates when the recheck is refused or returns a non-portal address", async () => {
    vi.spyOn(api, "askAssistant").mockResolvedValue(answer());
    vi.spyOn(api, "resolveHelpDestination")
      .mockRejectedValueOnce(new ApiError(404, "Not found"))
      .mockResolvedValueOnce({ access: "a1", id: "leave", href: "//evil.example" });
    open();
    await askQuestion("leave");
    const button = await screen.findByRole("button", { name: "Open Leave" });
    await userEvent.click(button);
    expect(await screen.findByText("That page isn't available to you.")).toBeInTheDocument();
    expect(refetchMe).toHaveBeenCalled();
    await userEvent.click(button);
    await waitFor(() => expect(api.resolveHelpDestination).toHaveBeenCalledTimes(2));
    expect(push).not.toHaveBeenCalled();
  });

  it("drops the whole conversation, including the new reply, when access changes", async () => {
    vi.spyOn(api, "askAssistant")
      .mockResolvedValueOnce(answer({ text: "Admin-only answer" }))
      .mockResolvedValueOnce(answer({ access: "a2", text: "Reply after the change" }));
    open();
    await askQuestion("first");
    await screen.findByText("Admin-only answer");
    await askQuestion("second");
    await waitFor(() => expect(refetchMe).toHaveBeenCalled());
    expect(screen.queryByText("Admin-only answer")).not.toBeInTheDocument();
    expect(screen.queryByText("Reply after the change")).not.toBeInTheDocument();
  });

  it("ignores a late reply after Clear", async () => {
    let finish: (r: AssistantReply) => void = () => {};
    vi.spyOn(api, "askAssistant").mockReturnValue(new Promise((resolve) => (finish = resolve)));
    open();
    await askQuestion("slow");
    await userEvent.click(screen.getByRole("button", { name: "Clear" }));
    finish(answer({ text: "Too late" }));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByText("Too late")).not.toBeInTheDocument();
    expect(within(screen.getByRole("log")).queryByText("slow")).not.toBeInTheDocument();
  });

  it("shows typed markup as plain text and stores nothing in the browser", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    vi.spyOn(api, "askAssistant").mockResolvedValue(answer({ kind: "fallback", text: "No match" }));
    const { container } = open();
    await askQuestion("<img src=x>");
    expect(await screen.findByText("<img src=x>")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(setItem).not.toHaveBeenCalled();
  });

  it("offers a retry after a failure without repeating the question", async () => {
    vi.spyOn(api, "askAssistant").mockRejectedValueOnce(new ApiError(0, "down")).mockResolvedValueOnce(answer());
    open();
    await askQuestion("leave");
    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Open Leave.")).toBeInTheDocument();
    expect(screen.getAllByText("leave")).toHaveLength(1);
  });

  it("focuses the input, minimises on Escape and makes no request while hidden", async () => {
    const onMinimise = vi.fn();
    const view = open({ onMinimise });
    expect(screen.getByLabelText("Ask a question")).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(onMinimise).toHaveBeenCalled();
    view.unmount();
    vi.mocked(api.suggestAssistantQuestions).mockClear();
    open({ visible: false });
    expect(api.suggestAssistantQuestions).not.toHaveBeenCalled();
  });
});

describe("assistant access identity and page context", () => {
  const me = {
    user_id: "u1", email: "x", roles: [], permissions: ["a"], client_relationships: [], client_services: {},
  } as unknown as Me;

  it("changes with permissions and View-As, but not with ordering", () => {
    const base = accessIdentity({ ...me, permissions: ["a", "b"] }, null);
    expect(accessIdentity({ ...me, permissions: ["b", "a"] }, null)).toBe(base);
    expect(accessIdentity(me, null)).not.toBe(base);
    expect(accessIdentity({ ...me, permissions: ["a", "b"] }, "key")).not.toBe(base);
  });

  it("maps pages, tabs and sub-tabs, and ignores unknown ones", () => {
    expect(contextFeatureIds("/", "")).toEqual(["dashboard"]);
    expect(contextFeatureIds("/services/merchandise", "tab=requests")).toEqual(["my-requests"]);
    expect(contextFeatureIds("/admin", "tab=invitations&invtab=history")).toEqual(["invitation-history"]);
    expect(contextFeatureIds("/admin", "tab=access&acctab=effective")).toEqual(["effective-access"]);
    expect(contextFeatureIds("/admin", "tab=audit&audittab=retention")).toEqual(["audit-retention"]);
    expect(contextFeatureIds("/admin", "tab=nope")).toEqual([]);
    // The API accepts at most five context ids.
    expect(contextFeatureIds("/admin", "tab=access").length).toBeLessThanOrEqual(5);
  });

  it("accepts only in-portal paths", () => {
    expect(isPortalPath("/leave")).toBe(true);
    for (const bad of ["//evil.example", "https://evil.example", "javascript:alert(1)", "/\\evil.example"]) {
      expect(isPortalPath(bad)).toBe(false);
    }
  });
});
