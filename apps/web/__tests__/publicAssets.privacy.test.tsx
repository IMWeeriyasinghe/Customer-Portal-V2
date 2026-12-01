import { render, screen } from "@testing-library/react";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { DocSectionCard } from "@/components/help/DocSectionCard";
import { ALL_DOC_SECTIONS } from "@/lib/docs/sections";

/**
 * Everything in public/ is served without sign-in, so documentation
 * screenshots must never live there.
 */
const web = resolve(__dirname, "..");

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

describe("public assets", () => {
  it("contains no guide documentation or screenshots", () => {
    expect(existsSync(join(web, "public/docs"))).toBe(false);
    expect(files(join(web, "public")).filter((f) => /screenshot|guide|help/i.test(f))).toEqual([]);
  });

  it("is never written to by a browser test", () => {
    const writers = files(join(web, "e2e")).filter((f) => /["'`](\.\/)?public\//.test(readFileSync(f, "utf8")));
    expect(writers).toEqual([]);
  });

  it("is not referenced for screenshots by app code", () => {
    const users = ["app", "components", "lib"]
      .flatMap((dir) => files(join(web, dir)))
      .filter((f) => readFileSync(f, "utf8").includes("/docs/screenshots"));
    expect(users).toEqual([]);
  });
});

describe("User Guide without screenshots", () => {
  const byId = new Map(ALL_DOC_SECTIONS.map((s) => [s.id, s]));

  it.each(ALL_DOC_SECTIONS.map((s) => [s.id, s] as const))("%s keeps its text and shows no broken image", (_id, section) => {
    const { container } = render(<DocSectionCard section={section} byId={byId} />);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.queryByRole("button", { name: /Enlarge screenshot/ })).toBeNull();
    expect(screen.getByText(section.content[0])).toBeInTheDocument();
    expect(screen.queryAllByText(/temporarily\s+unavailable/)).toHaveLength(section.images?.length ?? 0);
  });
});
