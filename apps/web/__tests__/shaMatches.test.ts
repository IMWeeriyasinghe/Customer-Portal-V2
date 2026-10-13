import { describe, expect, it } from "vitest";
import { isDeploymentInSync, shaMatches } from "@/lib/config";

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

describe("isDeploymentInSync", () => {
  // Round 9 regression: Management Overview's "Deployment" card reported
  // "Mismatch" in Dev even right after a correct deploy, because the
  // API's GIT_SHA/APP_VERSION app settings had gone stale across several
  // frontend-only rounds - this comparison itself was never the bug, but
  // it's now covered directly so a future change to it can't silently
  // regress the "unknown" vs. real-mismatch distinction.
  const sha = "f370397a6b0d311b279c9c5a10055a16a9acfd51";

  it("is in sync when both SHA and version agree (short frontend SHA vs. full API SHA)", () => {
    expect(
      isDeploymentInSync({ gitSha: sha.slice(0, 7), appVersion: "2.14.0" }, { git_sha: sha, version: "2.14.0" }),
    ).toBe(true);
  });

  it("is a real mismatch when the SHAs genuinely differ", () => {
    expect(
      isDeploymentInSync(
        { gitSha: sha, appVersion: "2.14.0" },
        { git_sha: "e3328507dfc1aef31700983b637f2551795262ef", version: "2.14.0" },
      ),
    ).toBe(false);
  });

  it("is a real mismatch when SHAs agree but the version label doesn't", () => {
    expect(isDeploymentInSync({ gitSha: sha, appVersion: "2.14.0" }, { git_sha: sha, version: "2.13.2" })).toBe(false);
  });

  it("is unknown (null), never a false Mismatch, when the frontend has no build SHA at all (plain local dev)", () => {
    expect(isDeploymentInSync({ gitSha: "", appVersion: "" }, { git_sha: sha, version: "2.14.0" })).toBeNull();
  });

  it("is unknown (null) when the API side has no SHA", () => {
    expect(isDeploymentInSync({ gitSha: sha, appVersion: "2.14.0" }, { git_sha: "", version: "" })).toBeNull();
  });

  it("ignores the version check entirely when the frontend build carries no app version", () => {
    expect(isDeploymentInSync({ gitSha: sha, appVersion: "" }, { git_sha: sha, version: "anything" })).toBe(true);
  });
});
