import { describe, expect, it } from "vitest";
import { shaMatches } from "@/lib/config";

describe("shaMatches", () => {
  it("matches a short frontend SHA prefix against the API's full SHA", () => {
    // Regression test: the deployment-mismatch banner previously used exact
    // string equality between the frontend's short (often 7-char) inlined
    // NEXT_PUBLIC_GIT_SHA and the API's full 40-char git_sha, which meant it
    // ALWAYS reported "mismatch" even when both were built from the exact
    // same commit.
    expect(shaMatches("d7b1177", "d7b1177682171a170279bf93d15721298fbbedf")).toBe(true);
  });

  it("matches when the API side is the shorter one", () => {
    expect(shaMatches("d7b1177682171a170279bf93d15721298fbbedf", "d7b1177")).toBe(true);
  });

  it("matches full-length identical SHAs", () => {
    const sha = "aa0a76057ca2b62cac30d479083cc3b0f7297b43";
    expect(shaMatches(sha, sha)).toBe(true);
  });

  it("is case-insensitive", () => {
    expect(shaMatches("D7B1177", "d7b1177682171a170279bf93d15721298fbbedf")).toBe(true);
  });

  it("reports a real mismatch between two genuinely different commits", () => {
    expect(shaMatches("d7b1177", "aa0a76057ca2b62cac30d479083cc3b0f7297b43")).toBe(false);
  });

  it("treats an empty or missing SHA on either side as not matching", () => {
    expect(shaMatches("", "aa0a76057ca2b62cac30d479083cc3b0f7297b43")).toBe(false);
    expect(shaMatches("d7b1177", "")).toBe(false);
  });
});
