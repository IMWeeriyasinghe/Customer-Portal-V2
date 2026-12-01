import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

/** Article ids declared in the API catalogue: the only place guide content lives. */
export function helpArticleIds(): Set<string> {
  const dir = resolve(__dirname, "../../../api/app/help_centre/articles");
  const source = readdirSync(dir)
    .filter((name) => name.endsWith(".py"))
    .map((name) => readFileSync(resolve(dir, name), "utf8"))
    .join("\n");
  return new Set([...source.matchAll(/\bArticle\(\s*id="([^"]+)"/g)].map((m) => m[1]));
}
