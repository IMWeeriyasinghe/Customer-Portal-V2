import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { CATEGORY_LABEL } from "../lib/whatsNew/actions";

/** D5: the API catalogue used "merchandise", which had no display label. */
describe("What's New category labels", () => {
  it("labels every category the API catalogue uses", () => {
    const source = readFileSync(resolve(__dirname, "../../api/app/whats_new/catalogue.py"), "utf8");
    const used = new Set([...source.matchAll(/category="([a-z-]+)"/g)].map((m) => m[1]));
    expect(used.has("merchandise")).toBe(true);
    expect([...used].filter((c) => !CATEGORY_LABEL[c])).toEqual([]);
  });
});
