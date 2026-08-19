import { useState } from "react";
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Combobox } from "@/components/ui/Combobox";

const OPTIONS = [
  { value: "", label: "All clients" },
  { value: "c1", label: "Acme Corp" },
  { value: "c2", label: "Beta Logistics" },
  { value: "c3", label: "Cascade Retail" },
];

function Controlled({ initial = "" }: { initial?: string }) {
  const [value, setValue] = useState(initial);
  return <Combobox label="Filter by client" value={value} onChange={setValue} options={OPTIONS} />;
}

describe("Combobox", () => {
  it("has correct ARIA combobox semantics", () => {
    render(<Combobox label="Filter by client" value="" onChange={vi.fn()} options={OPTIONS} />);
    const input = screen.getByRole("combobox", { name: "Filter by client" });
    expect(input).toHaveAttribute("aria-expanded", "false");
  });

  it("opens the listbox on focus and shows every option", async () => {
    const user = userEvent.setup();
    render(<Combobox label="Filter by client" value="" onChange={vi.fn()} options={OPTIONS} />);
    await user.click(screen.getByRole("combobox"));
    const listbox = await screen.findByRole("listbox", { name: "Filter by client" });
    expect(within(listbox).getAllByRole("option")).toHaveLength(4);
  });

  it("filters case-insensitively as the user types", async () => {
    const user = userEvent.setup();
    render(<Combobox label="Filter by client" value="" onChange={vi.fn()} options={OPTIONS} />);
    await user.click(screen.getByRole("combobox"));
    await user.type(screen.getByRole("combobox"), "beta");

    const listbox = await screen.findByRole("listbox");
    const opts = within(listbox).getAllByRole("option");
    expect(opts).toHaveLength(1);
    expect(opts[0]).toHaveTextContent("Beta Logistics");
  });

  it("shows a no-results state when nothing matches", async () => {
    const user = userEvent.setup();
    render(<Combobox label="Filter by client" value="" onChange={vi.fn()} options={OPTIONS} />);
    await user.click(screen.getByRole("combobox"));
    await user.type(screen.getByRole("combobox"), "zzz-nonexistent");

    expect(await screen.findByText("No matches")).toBeInTheDocument();
  });

  it("selects an option on click, updating the displayed label", async () => {
    const user = userEvent.setup();
    render(<Controlled />);
    await user.click(screen.getByRole("combobox"));
    await user.click(screen.getByRole("option", { name: "Acme Corp" }));

    expect(screen.getByRole("combobox")).toHaveValue("Acme Corp");
  });

  it("supports full keyboard selection: ArrowDown then Enter", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<Combobox label="Filter by client" value="" onChange={onChange} options={OPTIONS} />);
    const input = screen.getByRole("combobox");
    await user.click(input);
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");

    expect(onChange).toHaveBeenCalledWith("c1");
  });

  it("Escape closes without changing the selection", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<Combobox label="Filter by client" value="c1" onChange={onChange} options={OPTIONS} />);
    const input = screen.getByRole("combobox");
    await user.click(input);
    await user.type(input, "xyz");
    await user.keyboard("{Escape}");

    expect(onChange).not.toHaveBeenCalled();
    await waitFor(() => expect(input).toHaveValue("Acme Corp"));
  });

  it("clears back to the All option when that option is selected", async () => {
    const user = userEvent.setup();
    render(<Controlled initial="c1" />);
    const input = screen.getByRole("combobox");
    expect(input).toHaveValue("Acme Corp");

    await user.click(input);
    await user.click(screen.getByRole("option", { name: "All clients" }));
    expect(input).toHaveValue("All clients");
  });

  it("closes on outside click without changing the selection", async () => {
    const user = userEvent.setup();
    render(
      <div>
        <Combobox label="Filter by client" value="c1" onChange={vi.fn()} options={OPTIONS} />
        <button type="button">outside</button>
      </div>
    );
    await user.click(screen.getByRole("combobox"));
    await screen.findByRole("listbox");
    await user.click(screen.getByRole("button", { name: "outside" }));

    await waitFor(() => expect(screen.queryByRole("listbox")).not.toBeInTheDocument());
  });
});
