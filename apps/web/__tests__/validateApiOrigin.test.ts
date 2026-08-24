import { describe, it, expect } from "vitest";
import { validateApiOrigin } from "@/lib/validateApiOrigin";

const AZURE_ORIGIN = "https://app-dt-next-customer-portal-api-dev-d5byeuezdag3hfc5.southeastasia-01.azurewebsites.net";

describe("validateApiOrigin", () => {
  it("does nothing outside a production build (next dev)", () => {
    expect(() =>
      validateApiOrigin("http://127.0.0.1:8010", { isProduction: false, allowLocal: false })
    ).not.toThrow();
  });

  it("does nothing when explicitly allowed via ALLOW_LOCAL_API_ORIGIN", () => {
    expect(() =>
      validateApiOrigin("http://127.0.0.1:8010", { isProduction: true, allowLocal: true })
    ).not.toThrow();
  });

  it("accepts a valid HTTPS Azure origin in a production build", () => {
    expect(() =>
      validateApiOrigin(AZURE_ORIGIN, { isProduction: true, allowLocal: false })
    ).not.toThrow();
  });

  it("rejects a missing value in a production build", () => {
    expect(() => validateApiOrigin(undefined, { isProduction: true, allowLocal: false })).toThrow(
      /is not set/
    );
    expect(() => validateApiOrigin("", { isProduction: true, allowLocal: false })).toThrow(/is not set/);
    expect(() => validateApiOrigin("   ", { isProduction: true, allowLocal: false })).toThrow(/is not set/);
  });

  it("rejects the exact value that shipped once (http://127.0.0.1:8010), for some valid reason", () => {
    // Fails the https:// check first (also a real, valid rejection reason) -
    // the dedicated loopback-hostname rule is tested in isolation below.
    expect(() =>
      validateApiOrigin("http://127.0.0.1:8010", { isProduction: true, allowLocal: false })
    ).toThrow();
  });

  it("rejects 127.0.0.1 specifically via the loopback rule (isolated from the https:// rule)", () => {
    expect(() =>
      validateApiOrigin("https://127.0.0.1:8010", { isProduction: true, allowLocal: false })
    ).toThrow(/loopback/);
  });

  it("rejects localhost in a production build", () => {
    expect(() =>
      validateApiOrigin("https://localhost:8010", { isProduction: true, allowLocal: false })
    ).toThrow(/loopback/);
  });

  it("rejects other loopback forms (::1, 0.0.0.0)", () => {
    expect(() => validateApiOrigin("https://[::1]:8010", { isProduction: true, allowLocal: false })).toThrow(
      /loopback/
    );
    expect(() =>
      validateApiOrigin("https://0.0.0.0:8010", { isProduction: true, allowLocal: false })
    ).toThrow(/loopback/);
  });

  it("rejects a non-HTTPS origin in a production build", () => {
    expect(() =>
      validateApiOrigin("http://api.example.com", { isProduction: true, allowLocal: false })
    ).toThrow(/https/);
  });

  it("rejects a malformed URL", () => {
    expect(() =>
      validateApiOrigin("not a url", { isProduction: true, allowLocal: false })
    ).toThrow(/not a valid URL/);
  });

  it("rejects an origin with a path (would duplicate/corrupt every request URL)", () => {
    expect(() =>
      validateApiOrigin(`${AZURE_ORIGIN}/api/v1`, { isProduction: true, allowLocal: false })
    ).toThrow(/bare origin/);
  });
});
