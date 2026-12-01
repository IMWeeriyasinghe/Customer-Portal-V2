import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

/**
 * Fails when a control is added, renamed or removed without updating the Help
 * coverage list. See docs/help/AUTHORING.md for the two commands to run.
 */
it("docs/help/controls.json matches the controls in the web app", () => {
  const web = path.resolve(__dirname, "..");
  const actual = execFileSync(process.execPath, [path.join(web, "scripts/help-controls.mjs")], { encoding: "utf8" });
  const committed = readFileSync(path.resolve(web, "../../docs/help/controls.json"), "utf8");
  expect(JSON.parse(actual)).toEqual(JSON.parse(committed));
}, 30_000);
