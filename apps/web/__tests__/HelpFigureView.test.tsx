import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HelpFigureView } from "../components/help/HelpFigureView";

const headers = { Authorization: "secret-token" };
vi.mock("../lib/AuthContext", () => ({ useAuthContext: () => ({ headers }) }));

const figure = {
  id: "leave-balances", alt: "The Leave page with one person selected", caption: "Leave balances",
  width: 1440, height: 900,
  callouts: [
    { number: 1, label: "Search for a person.", x: 10, y: 20, width: 30, height: 5 },
    { number: 2, label: "Select their row.", x: 0, y: 0, width: 40, height: 6 },
  ],
};

describe("HelpFigureView", () => {
  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, blob: async () => new Blob() }));
  });

  it("loads the image with sign-in, never from a public address, and releases it", async () => {
    const view = render(<HelpFigureView figure={figure} />);
    const img = await screen.findByRole("img", { name: figure.alt });
    expect(img).toHaveAttribute("src", "blob:test");
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(String(url)).toMatch(/\/api\/v1\/help\/assets\/leave-balances$/);
    expect(init).toMatchObject({ headers });
    view.unmount();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:test");
  });

  it("gives every callout box a matching written step", () => {
    const { container } = render(<HelpFigureView figure={figure} />);
    const boxes = [...container.querySelectorAll("[data-callout]")].map((e) => e.getAttribute("data-callout"));
    expect(boxes).toEqual(["1", "2"]);
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual(["1Search for a person.", "2Select their row."]);
  });

  it("enlarges, traps focus, closes only itself on Escape and returns focus", async () => {
    const outerEscape = vi.fn();
    document.addEventListener("keydown", outerEscape);
    render(<HelpFigureView figure={figure} />);
    const opener = screen.getByRole("button", { name: /Enlarge screenshot/ });
    await userEvent.click(opener);
    const dialog = screen.getByRole("dialog", { name: "Leave balances" });
    expect(within(dialog).getByText("Select their row.")).toBeInTheDocument();
    const close = screen.getByRole("button", { name: "Close" });
    expect(close).toHaveFocus();
    await userEvent.tab();
    expect(close).toHaveFocus();
    outerEscape.mockClear();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(outerEscape).not.toHaveBeenCalled();
    expect(opener).toHaveFocus();
    document.removeEventListener("keydown", outerEscape);
  });

  it("keeps the written steps when the image is refused", async () => {
    vi.mocked(fetch).mockResolvedValue({ ok: false, status: 404 } as Response);
    render(<HelpFigureView figure={figure} />);
    await waitFor(() => expect(screen.getByText("This screenshot couldn't be loaded.")).toBeInTheDocument());
    expect(screen.getByText("Search for a person.")).toBeInTheDocument();
  });
});
