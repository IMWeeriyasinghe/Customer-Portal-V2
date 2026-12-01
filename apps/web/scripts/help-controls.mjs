/**
 * Lists every labelled control in the web app, read from its source with the
 * TypeScript parser. Used by the Help coverage matrix and its check.
 * Prints JSON: [{ file, kind, label }], one row per distinct control per file.
 */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const NATIVE = new Set(["button", "input", "select", "textarea", "a", "summary"]);
const COMPONENTS = new Set(["Link", "SearchableSelect", "SearchSelect", "DirectorySearch", "Combobox", "RichTextEditor", "SortableTh", "TeamSortTh", "ReqSortTh"]);

function files(dir) {
  return readdirSync(path.join(root, dir), { withFileTypes: true }).flatMap((e) => {
    const rel = path.join(dir, e.name);
    return e.isDirectory() ? files(rel) : /\.tsx$/.test(e.name) ? [rel] : [];
  });
}

/** Literal text inside an expression; a changing part becomes "…". */
function literal(node) {
  if (!node) return "";
  if (ts.isStringLiteralLike(node)) return node.text;
  if (ts.isTemplateExpression(node)) return node.head.text + node.templateSpans.map((s) => `…${s.literal.text}`).join("");
  if (ts.isConditionalExpression(node)) {
    return [literal(node.whenTrue), literal(node.whenFalse)].filter(Boolean).join(" / ");
  }
  if (ts.isParenthesizedExpression(node)) return literal(node.expression);
  if (ts.isBinaryExpression(node)) return literal(node.right) || literal(node.left);
  if (ts.isJsxElement(node) || ts.isJsxFragment(node)) return text(node);
  return "";
}

function text(element) {
  return element.children
    .map((c) => {
      if (ts.isJsxText(c)) return c.text;
      if (ts.isJsxExpression(c)) return literal(c.expression);
      if (ts.isJsxElement(c)) return text(c);
      return "";
    })
    .join(" ");
}

function attributes(opening) {
  const out = {};
  for (const a of opening.attributes.properties) {
    if (!ts.isJsxAttribute(a) || !a.initializer) continue;
    out[a.name.getText()] = ts.isStringLiteral(a.initializer) ? a.initializer.text : literal(a.initializer.expression);
  }
  return out;
}

const clean = (s) => s.replace(/&ldquo;|&rdquo;/g, '"').replace(/&apos;/g, "'").replace(/&[a-z]+;/g, " ").replace(/\s+/g, " ").trim().slice(0, 90);

const found = new Map();
for (const file of [...files("components"), ...files("app")]) {
  const source = ts.createSourceFile(file, readFileSync(path.join(root, file), "utf8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const labels = {}; // <label htmlFor="id">Text</label>
  const visit = (node, wrapper) => {
    let inside = wrapper;
    if (ts.isJsxElement(node) || ts.isJsxSelfClosingElement(node)) {
      const opening = ts.isJsxElement(node) ? node.openingElement : node;
      const tag = opening.tagName.getText(source);
      const a = attributes(opening);
      const own = ts.isJsxElement(node) ? text(node) : "";
      if (tag === "label") {
        if (a.htmlFor) labels[a.htmlFor] = clean(own);
        inside = clean(own);
      } else if (tag === "Field") inside = clean(a.label ?? "");
      if ((NATIVE.has(tag) || COMPONENTS.has(tag)) && a.type !== "hidden") {
        const shown = ["input", "select", "textarea"].includes(tag) ? "" : own;
        const label = clean(a["aria-label"] || a.label || shown || labels[a.id] || inside || a.placeholder || a.title || "");
        const kind = tag === "input" ? `input:${a.type || "text"}` : tag;
        const row = { file, kind, label: label || "(icon or changing text)" };
        found.set(JSON.stringify(row), row);
      }
    }
    ts.forEachChild(node, (child) => visit(child, inside));
  };
  visit(source, "");
}
const rows = [...found.values()].sort((x, y) => (x.file + x.kind + x.label < y.file + y.kind + y.label ? -1 : 1));
process.stdout.write(`${JSON.stringify(rows, null, 1)}\n`);
