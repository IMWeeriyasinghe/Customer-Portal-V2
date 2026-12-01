"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, type HelpArticle, type HelpFeature, type HelpHome } from "@/lib/api";
import { useAuthContext } from "@/lib/AuthContext";
import { isPortalPath } from "@/lib/help/context";
import { articleHref, useHelpArticle, useHelpHome, useHelpSearch } from "@/lib/help/useHelp";
import { useOptionalHelpDrawer } from "@/lib/help/HelpDrawerContext";
import { HelpArticleBody } from "./HelpArticleBody";
import { TourButtons } from "./TourButtons";

const border = { borderColor: "var(--dt-border-base)" };
const primary = { color: "var(--dt-text-primary)" };
const secondary = { color: "var(--dt-text-secondary)" };
const card =
  "block rounded-xl border bg-white p-4 transition hover:border-orange-300 hover:shadow-md focus-visible:outline-2 motion-reduce:transition-none";
const MAX_QUERY = 300;

/** Old links: /help?section=<id> and /help#help-section-<id>. */
function legacyArticleId(section: string | null, hash: string): string | null {
  if (section) return section;
  const match = /^#help-section-([a-z0-9.-]+)$/.exec(hash);
  return match ? match[1] : null;
}

export function HelpCentre() {
  const router = useRouter();
  const params = useSearchParams();
  const articleId = params.get("article");
  const section = params.get("section");

  useEffect(() => {
    if (articleId) return;
    const legacy = legacyArticleId(section, window.location.hash);
    if (legacy) router.replace(articleHref(legacy));
  }, [articleId, section, router]);

  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setQuery(draft.trim()), 250);
    return () => clearTimeout(timer);
  }, [draft]);
  // Opening an article, from a result or anywhere else, ends the search.
  useEffect(() => {
    setDraft("");
    setQuery("");
  }, [articleId]);

  const home = useHelpHome();
  const shownId = articleId ?? section;

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6 lg:px-8">
      <div
        className="rounded-2xl border p-5 sm:p-7"
        style={{ borderColor: "#f4c7ad", background: "linear-gradient(110deg, #fff0e8, #fff9e8)" }}
      >
        <h1 className="text-2xl font-bold" style={primary}>
          User Guide
        </h1>
        <p className="mt-1 text-sm" style={secondary}>
          Find guidance for the features available to you.
        </p>
        <label htmlFor="help-search" className="sr-only">
          Search the user guide
        </label>
        <input
          id="help-search"
          type="search"
          value={draft}
          maxLength={MAX_QUERY}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Search features, tasks or statuses…"
          className="dt-control mt-4 w-full max-w-2xl bg-white"
        />
      </div>

      {home.error ? (
        <Problem message="The guide couldn't be loaded." onRetry={home.retry} />
      ) : !home.data ? (
        <p role="status" className="mt-8 text-sm" style={secondary}>
          Loading the guide…
        </p>
      ) : (
        <div className="mt-6 flex flex-col gap-6 lg:flex-row lg:gap-8">
          <GuideNav home={home.data} activeId={shownId} />
          <div className="min-w-0 flex-1">
            {query ? (
              <Results query={query} onPick={() => setDraft("")} />
            ) : shownId ? (
              <Article key={shownId} id={shownId} />
            ) : (
              <Landing home={home.data} />
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function Problem({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="mt-6 rounded-xl border bg-white p-5" style={border}>
      <p style={primary}>{message}</p>
      <button type="button" onClick={onRetry} className="mt-3 min-h-11 rounded-md border px-4 text-sm font-semibold" style={border}>
        Try again
      </button>
    </div>
  );
}

function GuideNav({ home, activeId }: { home: HelpHome; activeId: string | null }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  return (
    <div className="lg:w-72 lg:shrink-0">
      <button
        type="button"
        aria-expanded={mobileOpen}
        aria-controls="help-nav"
        onClick={() => setMobileOpen((v) => !v)}
        className="min-h-11 w-full rounded-md border bg-white px-4 text-left text-sm font-semibold lg:hidden"
        style={border}
      >
        {mobileOpen ? "Hide topics" : "Browse topics"}
      </button>
      <nav
        id="help-nav"
        aria-label="User Guide topics"
        className={`${mobileOpen ? "block" : "hidden"} mt-2 lg:sticky lg:top-24 lg:mt-0 lg:block lg:max-h-[calc(100dvh-8rem)] lg:overflow-y-auto`}
      >
        <Link
          href="/help"
          aria-current={activeId ? undefined : "page"}
          onClick={() => setMobileOpen(false)}
          className="block rounded-md px-3 py-2 text-sm font-semibold hover:bg-orange-50"
          style={primary}
        >
          Guide home
        </Link>
        {home.categories.map((category) => {
          const active = category.articles.some((a) => a.id === activeId);
          return (
            // The key reopens the group when navigation moves into it.
            <details key={`${category.id}:${active}`} open={active} className="mt-1">
              <summary className="cursor-pointer rounded-md px-3 py-2 text-sm font-medium hover:bg-orange-50 focus-visible:outline-2" style={primary}>
                {category.label}{" "}
                <span className="text-xs" style={secondary}>
                  ({category.articles.length})
                </span>
              </summary>
              <ul className="mb-2 ml-3 border-l pl-2" style={border}>
                {category.articles.map((article) => {
                  const current = article.id === activeId;
                  return (
                    <li key={article.id}>
                      <Link
                        href={articleHref(article.id)}
                        aria-current={current ? "page" : undefined}
                        onClick={() => setMobileOpen(false)}
                        className={`block rounded-md px-2 py-1.5 text-sm hover:bg-orange-50 ${current ? "font-semibold" : ""}`}
                        style={current ? { color: "#b9341b", background: "#fff0e8" } : secondary}
                      >
                        {article.title}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </details>
          );
        })}
      </nav>
    </div>
  );
}

function Landing({ home }: { home: HelpHome }) {
  const drawer = useOptionalHelpDrawer();
  const all = home.categories.flatMap((c) => c.articles);
  const popular = all.filter((a) => a.popular && !a.workflow).slice(0, 6);
  const workflows = all.filter((a) => a.workflow);
  const started = home.categories.find((c) => c.id === "getting-started")?.articles ?? [];
  const recent = all
    .filter((a) => a.introduced_in)
    .sort((a, b) => b.introduced_in.localeCompare(a.introduced_in, "en", { numeric: true }))
    .slice(0, 6);
  const groups = [
    { title: "Getting started", articles: started.slice(0, 3) },
    { title: "Popular topics", articles: popular },
    { title: "Step-by-step workflows", articles: workflows },
    { title: "Recently added", articles: recent },
  ].filter((g) => g.articles.length > 0);

  return (
    <div className="space-y-8">
      <section aria-label="Portal Assistant" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-white p-4" style={border}>
        <div>
          <h2 className="text-lg font-semibold" style={primary}>
            Ask the Portal Assistant
          </h2>
          <p className="text-sm" style={secondary}>
            Get quick answers from this guide.
          </p>
        </div>
        <button
          type="button"
          onClick={() => drawer?.openAssistant()}
          className="min-h-11 rounded-md px-4 text-sm font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-2"
          style={{ background: "#b9341b" }}
        >
          Ask a question
        </button>
      </section>
      {groups.map(({ title, articles }) => (
        <section key={title} aria-label={title}>
          <h2 className="mb-3 text-lg font-semibold" style={primary}>
            {title}
          </h2>
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {articles.map((article) => (
              <li key={article.id}>
                <Link href={articleHref(article.id)} className={`${card} h-full`} style={border}>
                  <span className="block font-semibold" style={primary}>
                    {article.title}
                  </span>
                  <span className="mt-1 block text-sm" style={secondary}>
                    {article.summary}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <section aria-label="All topics">
        <h2 className="mb-3 text-lg font-semibold" style={primary}>
          All topics
        </h2>
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {home.categories.map((category) => (
            <li key={category.id}>
              <Link href={articleHref(category.articles[0].id)} className={card} style={border}>
                <span className="block font-semibold" style={primary}>
                  {category.label}
                </span>
                <span className="mt-1 block text-sm" style={secondary}>
                  {category.articles.length === 1 ? "1 article" : `${category.articles.length} articles`}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function Results({ query, onPick }: { query: string; onPick: () => void }) {
  const { data, error, retry } = useHelpSearch(query);
  if (error) return <Problem message="Search isn't available right now." onRetry={retry} />;
  return (
    <section aria-label="Search results">
      <p role="status" className="mb-3 text-sm" style={secondary}>
        {!data
          ? "Searching…"
          : data.results.length === 0
            ? "No results. Try different words, or browse the topics."
            : `${data.results.length} ${data.results.length === 1 ? "result" : "results"}`}
      </p>
      <ul className="space-y-3">
        {data?.results.map((result) => (
          <li key={result.article_id}>
            <Link href={articleHref(result.article_id, result.block_id)} onClick={onPick} className={card} style={border}>
              <span className="block text-xs font-medium" style={secondary}>
                {result.category_label}
              </span>
              <span className="block font-semibold" style={primary}>
                {result.title}
              </span>
              <span className="mt-1 block text-sm" style={secondary}>
                {result.snippet}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Article({ id }: { id: string }) {
  const { data: article, error, retry } = useHelpArticle(id);

  // The target only exists once the article has loaded.
  const loadedId = article?.id;
  useEffect(() => {
    if (!loadedId) return;
    const anchor = decodeURIComponent(window.location.hash.slice(1));
    if (anchor) document.getElementById(anchor)?.scrollIntoView?.({ block: "start" });
  }, [loadedId]);

  if (error) {
    // A missing article and a restricted one must look the same.
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) {
      return (
        <div className="rounded-xl border bg-white p-6" style={border}>
          <h2 className="text-lg font-semibold" style={primary}>
            This article isn&apos;t available
          </h2>
          <p className="mt-1 text-sm" style={secondary}>
            It may have moved, or it may not be available to you.
          </p>
          <Link href="/help" className="mt-3 inline-block text-sm font-semibold underline" style={primary}>
            Go to the guide home page
          </Link>
        </div>
      );
    }
    return <Problem message="This article couldn't be loaded." onRetry={retry} />;
  }
  if (!article) {
    return (
      <p role="status" className="text-sm" style={secondary}>
        Loading article…
      </p>
    );
  }

  const sections = article.blocks.filter((b) => b.heading);
  return (
    <div className="flex gap-8">
      <article className="max-w-3xl min-w-0 flex-1">
        <nav aria-label="Breadcrumb" className="text-sm" style={secondary}>
          <Link href="/help" className="underline-offset-2 hover:underline">
            User Guide
          </Link>
          <span aria-hidden="true"> › </span>
          {article.category_label}
        </nav>
        <h2 className="mt-2 text-2xl font-bold" style={primary}>
          {article.title}
        </h2>
        <p className="mt-1" style={secondary}>
          {article.summary}
        </p>
        <Destinations features={article.destinations} />
        <div className="mt-2">
          <TourButtons tourIds={article.tour_ids} />
        </div>
        {article.introduced_in && (
          <p className="mt-3 text-sm" style={secondary}>
            Added in version {article.introduced_in}.{" "}
            <Link href="/whats-new" className="underline">
              See What&apos;s New
            </Link>
          </p>
        )}
        {sections.length > 1 && (
          <details className="mt-5 rounded-lg border bg-white p-3 xl:hidden" style={border}>
            <summary className="cursor-pointer text-sm font-semibold">On this page</summary>
            <Contents sections={sections} />
          </details>
        )}
        <div className="mt-7">
          <HelpArticleBody blocks={article.blocks} />
        </div>
        <ArticleLinks article={article} />
      </article>
      {sections.length > 1 && (
        <aside aria-label="On this page" className="sticky top-24 hidden w-52 shrink-0 self-start xl:block">
          <p className="text-sm font-semibold" style={primary}>
            On this page
          </p>
          <Contents sections={sections} />
        </aside>
      )}
    </div>
  );
}

function Contents({ sections }: { sections: HelpArticle["blocks"] }) {
  return (
    <ul className="mt-2 space-y-1.5 text-sm">
      {sections.map((s) => (
        <li key={s.id}>
          <a href={`#${s.id}`} className="underline-offset-2 hover:underline" style={secondary}>
            {s.heading}
          </a>
        </li>
      ))}
    </ul>
  );
}

function Destinations({ features }: { features: HelpFeature[] }) {
  const { headers } = useAuthContext();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  if (features.length === 0) return null;

  async function open(id: string) {
    setBusy(true);
    setFailed(false);
    try {
      // Rechecked immediately before navigating.
      const { href } = await api.resolveHelpDestination(headers, id);
      if (!isPortalPath(href)) throw new Error("Unexpected destination");
      router.push(href);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-4">
      <div className="flex flex-wrap gap-2">
        {features.map((feature) => (
          <button
            key={feature.id}
            type="button"
            disabled={busy}
            onClick={() => void open(feature.id)}
            className="min-h-11 rounded-md px-4 text-sm font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60"
            style={{ background: "#b9341b" }}
          >
            Open {feature.name}
          </button>
        ))}
      </div>
      {failed && (
        <p role="alert" className="mt-2 text-sm text-red-800">
          That page couldn&apos;t be opened. Your access may have changed.
        </p>
      )}
    </div>
  );
}

function ArticleLinks({ article }: { article: HelpArticle }) {
  return (
    <>
      {article.related.length > 0 && (
        <section className="mt-10" aria-label="Related articles">
          <h2 className="mb-3 text-lg font-semibold" style={primary}>
            Related articles
          </h2>
          <ul className="grid gap-3 sm:grid-cols-2">
            {article.related.map((link) => (
              <li key={link.id}>
                <Link href={articleHref(link.id)} className={`${card} h-full text-sm font-semibold`} style={{ ...border, ...primary }}>
                  {link.title}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      <nav aria-label="Previous and next articles" className="mt-8 flex justify-between gap-4 border-t pt-4 text-sm" style={border}>
        {article.previous ? (
          <Link href={articleHref(article.previous.id)} className="hover:underline" style={primary}>
            <span aria-hidden="true">← </span>
            <span className="sr-only">Previous: </span>
            {article.previous.title}
          </Link>
        ) : (
          <span />
        )}
        {article.next && (
          <Link href={articleHref(article.next.id)} className="text-right hover:underline" style={primary}>
            <span className="sr-only">Next: </span>
            {article.next.title}
            <span aria-hidden="true"> →</span>
          </Link>
        )}
      </nav>
    </>
  );
}
