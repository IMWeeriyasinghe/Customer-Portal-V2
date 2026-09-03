import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

vi.mock("@/lib/config", () => ({
  buildInfo: {
    appVersion: "2.1.0",
    gitSha: "77fceaf1234567890abcdef",
    buildId: "42",
    buildTime: "2026-09-03T00:00:00Z",
    environment: "azure-dev",
  },
  shortVersionLabel: () => "v2.1.0 · DEV · 77fceaf",
}));

import { VersionFooter } from "@/components/shell/VersionFooter";

describe("VersionFooter", () => {
  it("shows the product name and the actually-deployed version/env/commit, never a hard-coded example", async () => {
    render(<VersionFooter collapsed={false} />);
    expect(screen.getByText("Customer Portal V2")).toBeInTheDocument();
    expect(screen.getByText("v2.1.0 · DEV · 77fceaf")).toBeInTheDocument();
  });

  it("collapses to just the version number when the sidebar is collapsed", async () => {
    render(<VersionFooter collapsed={true} />);
    expect(screen.queryByText("Customer Portal V2")).not.toBeInTheDocument();
    expect(screen.getByText("v2.1.0")).toBeInTheDocument();
  });

  it("carries the full build metadata in the title attribute for a hover/focus tooltip", async () => {
    render(<VersionFooter collapsed={false} />);
    const label = screen.getByText("v2.1.0 · DEV · 77fceaf");
    const container = label.closest("[title]");
    expect(container?.getAttribute("title")).toContain("commit 77fceaf12345");
    expect(container?.getAttribute("title")).toContain("build 42");
  });
});
