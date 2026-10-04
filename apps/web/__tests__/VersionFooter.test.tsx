import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

const mockBuildInfo = vi.hoisted(() => ({
  appVersion: "2.1.0",
  gitSha: "77fceaf1234567890abcdef",
  buildId: "42",
  buildTime: "2026-09-03T00:00:00Z",
  environment: "azure-dev",
  releaseDate: "",
}));

vi.mock("@/lib/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/config")>();
  return {
    ...actual,
    buildInfo: mockBuildInfo,
    shortVersionLabel: () => "v2.1.0 · DEV · 77fceaf",
  };
});

import { VersionFooter } from "@/components/shell/VersionFooter";

afterEach(() => {
  mockBuildInfo.releaseDate = "";
});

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

  it("the container stays wrap/overflow-safe (min-w-0 + break-words) regardless of collapsed state", async () => {
    const { container: expanded } = render(<VersionFooter collapsed={false} />);
    const expandedRoot = expanded.firstElementChild as HTMLElement;
    expect(expandedRoot.className).toContain("min-w-0");
    expect(expandedRoot.className).toContain("break-words");

    const { container: collapsed } = render(<VersionFooter collapsed={true} />);
    const collapsedRoot = collapsed.firstElementChild as HTMLElement;
    expect(collapsedRoot.className).toContain("min-w-0");
    expect(collapsedRoot.className).toContain("break-words");
  });

  describe("release date (deployment-pipeline-supplied NEXT_PUBLIC_RELEASE_DATE)", () => {
    it("renders a release date from build metadata formatted as 'DD Mon YYYY', not the raw ISO string", async () => {
      mockBuildInfo.releaseDate = "2026-10-02";
      render(<VersionFooter collapsed={false} />);
      expect(screen.getByText("Released 02 Oct 2026")).toBeInTheDocument();
      expect(screen.queryByText(/2026-10-02/)).not.toBeInTheDocument();
    });

    it("includes the formatted release date in the tooltip/aria-label too", async () => {
      mockBuildInfo.releaseDate = "2026-10-02";
      render(<VersionFooter collapsed={false} />);
      const row = screen.getByText("Released 02 Oct 2026");
      const container = row.closest("[title]");
      expect(container?.getAttribute("title")).toContain("released 02 Oct 2026");
      expect(container?.getAttribute("aria-label")).toContain("released 02 Oct 2026");
    });

    it("renders no third row at all when neither a release date nor any other build metadata is present (genuinely empty/local run)", async () => {
      mockBuildInfo.releaseDate = "";
      mockBuildInfo.appVersion = "";
      render(<VersionFooter collapsed={false} />);
      expect(screen.queryByText(/^Released/)).not.toBeInTheDocument();
      expect(screen.queryByText("Release date unavailable")).not.toBeInTheDocument();
      mockBuildInfo.appVersion = "2.1.0";
    });

    it("v2.11.1: shows a 'Release date unavailable' fallback row when this is a real deployed build (appVersion set) but releaseDate is empty - never a blank/broken row, and never silently omitted", async () => {
      mockBuildInfo.releaseDate = "";
      render(<VersionFooter collapsed={false} />);
      expect(screen.queryByText(/^Released/)).not.toBeInTheDocument();
      expect(screen.getByText("Release date unavailable")).toBeInTheDocument();
    });

    it("falls back to 'Release date unavailable' on an unparseable value too, rather than a broken string", async () => {
      mockBuildInfo.releaseDate = "not-a-date";
      render(<VersionFooter collapsed={false} />);
      expect(screen.queryByText(/not-a-date/)).not.toBeInTheDocument();
      expect(screen.getByText("Release date unavailable")).toBeInTheDocument();
    });

    it("collapsed mode never shows the release-date row (real date or fallback), but the real date is still reachable via the tooltip", async () => {
      mockBuildInfo.releaseDate = "2026-10-02";
      render(<VersionFooter collapsed={true} />);
      expect(screen.queryByText(/^Released/)).not.toBeInTheDocument();
      expect(screen.queryByText("Release date unavailable")).not.toBeInTheDocument();
      const collapsedLabel = screen.getByText("v2.1.0");
      const container = collapsedLabel.closest("[title]");
      expect(container?.getAttribute("title")).toContain("released 02 Oct 2026");
    });

    it("collapsed mode with no release date at all does not show the fallback row either", async () => {
      mockBuildInfo.releaseDate = "";
      render(<VersionFooter collapsed={true} />);
      expect(screen.queryByText("Release date unavailable")).not.toBeInTheDocument();
    });
  });
});
