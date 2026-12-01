import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Everything in public/ is served without sign-in. Guide screenshots once
 * lived there and exposed a real administrator's name and email address.
 * Help images must be served by the authenticated help API instead.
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

  it("the old bundled guide has not returned", () => {
    expect(existsSync(join(web, "lib/docs"))).toBe(false);
  });

  it("guided tour text is served by the API, not bundled", () => {
    expect(existsSync(join(web, "lib/tours/definitions"))).toBe(false);
    const bundled = ["app", "components", "lib"]
      .flatMap((dir) => files(join(web, dir)))
      .filter((f) => /tour_id:\s*["'](onboarding|release)-/.test(readFileSync(f, "utf8")));
    expect(bundled).toEqual([]);
  });
});
