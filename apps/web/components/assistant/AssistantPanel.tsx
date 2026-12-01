"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { api, ApiError, type AssistantReply, type HelpFeature, type HelpFigure } from "@/lib/api";
import { useAuthContext } from "@/lib/AuthContext";
import { contextFeatureIds, isPortalPath } from "@/lib/help/context";
import { TourButtons } from "@/components/help/TourButtons";
import { HelpFigureView } from "@/components/help/HelpFigureView";
import { articleHref } from "@/lib/help/useHelp";
import { useMe } from "@/lib/MeContext";
import { useIsMobile } from "@/lib/useIsMobile";

const MAX_CHARS = 300;
const MAX_MESSAGES = 60;

type Message =
  | { id: number; from: "user"; text: string }
  | { id: number; from: "assistant"; reply: AssistantReply }
  | { id: number; from: "error"; text: string; retry?: string };
type NewMessage = Message extends infer M ? (M extends Message ? Omit<M, "id"> : never) : never;

const border = { borderColor: "var(--dt-border-base)" };
const chip =
  "min-h-11 rounded-2xl border bg-white px-3 py-2 text-left text-sm transition-colors hover:bg-orange-50 focus-visible:outline-2 disabled:opacity-60 motion-reduce:transition-none";
const iconButton =
  "flex h-11 w-11 items-center justify-center rounded-md text-white hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-white";

/**
 * The conversation lives only in this component's memory. Closing, or any
 * access change (see accessIdentity), unmounts it and erases everything.
 */
export function AssistantPanel({
  visible,
  onMinimise,
  onClose,
}: {
  visible: boolean;
  onMinimise: () => void;
  onClose: () => void;
}) {
  const { headers } = useAuthContext();
  const { refetchMe } = useMe();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams().toString();
  const isMobile = useIsMobile(640);

  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [intro, setIntro] = useState<{ welcome: string; suggestions: string[] } | null>(null);
  const [introFailed, setIntroFailed] = useState(false);
  const [introAttempt, setIntroAttempt] = useState(0);

  const panelRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const latestQuestionRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const accessRef = useRef<string | null>(null);
  const previousArticleRef = useRef("");
  const requestRef = useRef<AbortController | null>(null);
  const nextId = useRef(1);

  const add = useCallback((message: NewMessage) => {
    const id = nextId.current++;
    setMessages((all) => [...all, { ...message, id } as Message].slice(-MAX_MESSAGES));
  }, []);

  const reset = useCallback(() => {
    requestRef.current?.abort();
    requestRef.current = null;
    previousArticleRef.current = "";
    setMessages([]);
    setDraft("");
    setBusy(false);
  }, []);

  /** False when access changed on the server: everything already shown is dropped first. */
  const accessUnchanged = useCallback(
    (access: string) => {
      if (accessRef.current === null || accessRef.current === access) {
        accessRef.current = access;
        return true;
      }
      accessRef.current = access;
      reset();
      setIntro(null);
      setIntroAttempt((n) => n + 1);
      refetchMe();
      return false;
    },
    [refetchMe, reset],
  );

  /** Signed out, deactivated or refused: nothing already shown may stay on screen. */
  const clearIfRefused = useCallback(
    (err: unknown) => {
      if (!(err instanceof ApiError) || (err.status !== 401 && err.status !== 403)) return false;
      accessRef.current = null;
      reset();
      setIntro(null);
      refetchMe();
      return true;
    },
    [refetchMe, reset],
  );

  useEffect(() => () => requestRef.current?.abort(), []);

  // Suggestions follow the page, and double as the access recheck.
  useEffect(() => {
    if (!visible || !headers) return;
    const controller = new AbortController();
    const load = () => {
      api
        .suggestAssistantQuestions(headers, contextFeatureIds(pathname, search), controller.signal)
        .then((r) => {
          if (controller.signal.aborted || !accessUnchanged(r.access)) return;
          setIntro({ welcome: r.welcome, suggestions: r.suggestions });
          setIntroFailed(false);
        })
        .catch((err: unknown) => {
          if (controller.signal.aborted) return;
          clearIfRefused(err);
          setIntroFailed(true);
        });
    };
    load();
    window.addEventListener("focus", load);
    return () => {
      window.removeEventListener("focus", load);
      controller.abort();
    };
  }, [visible, headers, pathname, search, introAttempt, accessUnchanged, clearIfRefused]);

  useEffect(() => {
    if (visible) inputRef.current?.focus();
  }, [visible]);

  useEffect(() => {
    // Keep the latest question at the top, so a long answer is read from its
    // start rather than its end.
    // Only the message list is scrolled: scrollIntoView would also scroll the
    // overflow-hidden panel and push its header out of view.
    const list = scrollRef.current;
    const last = messages[messages.length - 1];
    if (!list || !last) return;
    const question = latestQuestionRef.current;
    if (last.from === "assistant" && question) {
      list.scrollTop += question.getBoundingClientRect().top - list.getBoundingClientRect().top - 12;
    } else {
      list.scrollTop = list.scrollHeight;
    }
  }, [messages, busy]);

  const navigate = useCallback(
    async (featureId: string, signal: AbortSignal) => {
      const destination = await api.resolveHelpDestination(headers, featureId, signal);
      if (signal.aborted || !accessUnchanged(destination.access) || !isPortalPath(destination.href)) return;
      router.push(destination.href);
      if (isMobile) onMinimise();
    },
    [accessUnchanged, headers, isMobile, onMinimise, router],
  );

  /** One request at a time; an aborted or superseded one never touches state. */
  const run = useCallback(
    async (action: (signal: AbortSignal) => Promise<void>, onError: (err: unknown) => void) => {
      requestRef.current?.abort();
      const controller = new AbortController();
      requestRef.current = controller;
      setBusy(true);
      try {
        await action(controller.signal);
      } catch (err) {
        if (!controller.signal.aborted) {
          if (clearIfRefused(err)) setIntroFailed(true);
          else onError(err);
        }
      } finally {
        if (requestRef.current === controller) {
          requestRef.current = null;
          setBusy(false);
        }
      }
    },
    [clearIfRefused],
  );

  const openFeature = useCallback(
    (featureId: string) =>
      run(
        (signal) => navigate(featureId, signal),
        (err) => {
          const gone = err instanceof ApiError && err.status === 404;
          if (gone) refetchMe();
          add({
            from: "error",
            text: gone ? "That page isn't available to you." : "I couldn't open that page. Please try again.",
          });
        },
      ),
    [add, navigate, refetchMe, run],
  );

  const ask = useCallback(
    (question: string, { echo = true }: { echo?: boolean } = {}) => {
      const query = question.trim().slice(0, MAX_CHARS);
      if (!query || busy || !headers) return;
      if (echo) add({ from: "user", text: query });
      setDraft("");
      void run(
        async (signal) => {
          const reply = await api.askAssistant(
            headers,
            {
              query,
              context_feature_ids: contextFeatureIds(pathname, search),
              previous_article_id: previousArticleRef.current,
            },
            signal,
          );
          if (signal.aborted || !accessUnchanged(reply.access)) return;
          if (reply.article_id) previousArticleRef.current = reply.article_id;
          add({ from: "assistant", reply });
          if (reply.navigate_to) await navigate(reply.navigate_to, signal);
        },
        (err) =>
          add({
            from: "error",
            text:
              err instanceof ApiError && err.status === 429
                ? "You've asked a lot of questions in a short time. Please wait a moment, then try again."
                : "I couldn't get an answer. Please try again.",
            retry: query,
          }),
      );
      inputRef.current?.focus();
    },
    [accessUnchanged, add, busy, headers, navigate, pathname, run, search],
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    ask(draft);
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Escape") {
      e.stopPropagation();
      onMinimise();
      return;
    }
    // Only the mobile sheet is modal; on desktop the page stays usable.
    if (e.key !== "Tab" || !isMobile) return;
    const items = panelRef.current?.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled])',
    );
    if (!items?.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  const latestQuestionId = messages.findLast((m) => m.from === "user")?.id;

  const followLink = () => {
    if (isMobile) onMinimise();
  };

  return (
    <div
      ref={panelRef}
      role="dialog"
      aria-modal={isMobile && visible ? true : undefined}
      aria-labelledby="dt-assistant-title"
      data-assistant=""
      hidden={!visible}
      onKeyDown={onKeyDown}
      className={`fixed inset-0 flex-col overflow-hidden bg-white shadow-2xl sm:inset-auto sm:right-6 sm:bottom-6 sm:h-[min(40rem,calc(100dvh-var(--dt-header-height)-5rem))] sm:w-[25rem] sm:rounded-2xl sm:border print:hidden ${visible ? "flex" : "hidden"}`}
      style={{ zIndex: "var(--dt-z-assistant)", ...border }}
    >
      <header
        className="flex items-center gap-1 py-2 pr-2 pl-4 text-white"
        style={{ background: "linear-gradient(110deg, #a31826, #c2410c)" }}
      >
        <h2 id="dt-assistant-title" className="flex-1 text-base font-semibold">
          Portal Assistant
        </h2>
        <button
          type="button"
          onClick={() => {
            reset();
            inputRef.current?.focus();
          }}
          className="min-h-11 rounded-md px-2 text-sm hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-white"
        >
          Clear
        </button>
        <button type="button" onClick={onMinimise} aria-label="Minimise Portal Assistant" className={iconButton}>
          <span aria-hidden="true">–</span>
        </button>
        <button type="button" onClick={onClose} aria-label="Close Portal Assistant and clear the conversation" className={iconButton}>
          <span aria-hidden="true">✕</span>
        </button>
      </header>

      <div ref={scrollRef} className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4" style={{ background: "var(--dt-surface-50)" }}>
        {intro ? (
          <Bubble>
            <p>{intro.welcome}</p>
          </Bubble>
        ) : introFailed ? (
          <Bubble>
            <p role="alert">Help couldn&apos;t be loaded.</p>
            <button type="button" className={`${chip} mt-2`} style={border} onClick={() => setIntroAttempt((n) => n + 1)}>
              Try again
            </button>
          </Bubble>
        ) : (
          <p role="status" className="text-sm" style={{ color: "var(--dt-text-secondary)" }}>
            Loading help…
          </p>
        )}

        {messages.length === 0 && intro && intro.suggestions.length > 0 && (
          <Suggestions label="Suggested questions" items={intro.suggestions} disabled={busy} onPick={ask} />
        )}

        <div role="log" aria-live="polite" aria-label="Conversation" className="space-y-4">
          {messages.map((message) => {
            if (message.from === "user") {
              return (
                <div
                  key={message.id}
                  ref={message.id === latestQuestionId ? latestQuestionRef : undefined}
                  className="flex justify-end"
                >
                  <p
                    className="max-w-[85%] rounded-2xl rounded-br-sm px-3.5 py-2 text-sm break-words text-white"
                    style={{ background: "#b9341b" }}
                  >
                    <span className="sr-only">You: </span>
                    {message.text}
                  </p>
                </div>
              );
            }
            if (message.from === "error") {
              const { retry } = message;
              return (
                <Bubble key={message.id}>
                  <p>{message.text}</p>
                  {retry && (
                    <button
                      type="button"
                      disabled={busy}
                      className={`${chip} mt-2`}
                      style={border}
                      onClick={() => ask(retry, { echo: false })}
                    >
                      Try again
                    </button>
                  )}
                </Bubble>
              );
            }
            return (
              <Reply
                key={message.id}
                reply={message.reply}
                busy={busy}
                onAsk={ask}
                onOpen={(id) => void openFeature(id)}
                onFollowLink={followLink}
                onStartTour={onMinimise}
              />
            );
          })}
        </div>

        {busy && (
          <p role="status" className="text-sm" style={{ color: "var(--dt-text-secondary)" }}>
            Searching the guide…
          </p>
        )}
      </div>

      <div className="border-t bg-white p-3" style={border}>
        <form onSubmit={onSubmit} className="flex gap-2">
          <label htmlFor="dt-assistant-input" className="sr-only">
            Ask a question
          </label>
          <input
            ref={inputRef}
            id="dt-assistant-input"
            value={draft}
            maxLength={MAX_CHARS}
            autoComplete="off"
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Ask a question…"
            className="dt-control min-w-0 flex-1"
          />
          <button
            type="submit"
            disabled={busy || !draft.trim()}
            className="min-h-11 rounded-md px-4 text-sm font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-50"
            style={{ background: "#b9341b" }}
          >
            Send
          </button>
        </form>
        <p className="mt-2 flex flex-wrap justify-between gap-x-3 text-xs" style={{ color: "var(--dt-text-secondary)" }}>
          <span>Powered by the Customer Portal User Guide.</span>
          <Link href="/help" onClick={followLink} className="-my-2 inline-flex min-h-11 items-center underline focus-visible:outline-2 sm:my-0 sm:min-h-6">
            Open Help Centre
          </Link>
        </p>
      </div>
    </div>
  );
}

function Bubble({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="max-w-[92%] rounded-2xl rounded-bl-sm border bg-white px-3.5 py-2.5 text-sm leading-relaxed break-words"
      style={{ ...border, color: "var(--dt-text-primary)" }}
    >
      {children}
    </div>
  );
}

function FigurePreview({ figure }: { figure: HelpFigure }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-3">
      <button type="button" aria-expanded={open} className={chip} style={border} onClick={() => setOpen((v) => !v)}>
        {open ? "Hide screenshot" : "Show screenshot"}
      </button>
      {open && (
        <div className="mt-2">
          <HelpFigureView figure={figure} />
        </div>
      )}
    </div>
  );
}

function Suggestions({
  label,
  items,
  disabled,
  onPick,
}: {
  label: string;
  items: string[];
  disabled: boolean;
  onPick: (question: string) => void;
}) {
  return (
    <div>
      <p className="mb-2 text-xs font-semibold" style={{ color: "var(--dt-text-secondary)" }}>
        {label}
      </p>
      <div className="flex flex-col items-start gap-2">
        {items.map((question) => (
          <button key={question} type="button" disabled={disabled} className={chip} style={border} onClick={() => onPick(question)}>
            {question}
          </button>
        ))}
      </div>
    </div>
  );
}

function OpenButton({ feature, busy, onOpen }: { feature: HelpFeature; busy: boolean; onOpen: (id: string) => void }) {
  return (
    <button
      type="button"
      disabled={busy}
      onClick={() => onOpen(feature.id)}
      className="min-h-11 rounded-md px-3 py-2 text-left text-sm font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60"
      style={{ background: "#b9341b" }}
    >
      Open {feature.name}
    </button>
  );
}

function Reply({
  reply,
  busy,
  onAsk,
  onOpen,
  onFollowLink,
  onStartTour,
}: {
  reply: AssistantReply;
  busy: boolean;
  onAsk: (question: string) => void;
  onOpen: (featureId: string) => void;
  onFollowLink: () => void;
  onStartTour: () => void;
}) {
  return (
    <div className="space-y-3">
      <Bubble>
        <span className="sr-only">Portal Assistant: </span>
        <p>{reply.text}</p>

        {reply.steps.length > 0 && (
          <ol className="mt-3 space-y-2">
            {reply.steps.map((step, i) => (
              <li key={i} className="flex gap-2.5">
                <span
                  aria-hidden="true"
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white"
                  style={{ background: "#b9341b" }}
                >
                  {i + 1}
                </span>
                <span>{step}</span>
              </li>
            ))}
          </ol>
        )}

        {reply.notes.map((note) => (
          <p key={note} className="mt-3 rounded-md border-l-4 border-amber-500 bg-amber-50 px-3 py-2 text-amber-950">
            {note}
          </p>
        ))}

        {reply.figure && (
          // The image is requested only when this is opened.
          <FigurePreview figure={reply.figure} />
        )}

        {reply.choices.length > 0 && (
          <ul className="mt-3 space-y-2">
            {reply.choices.map((choice) => (
              <li key={choice.article_id}>
                <button
                  type="button"
                  disabled={busy}
                  className={`${chip} w-full`}
                  style={border}
                  onClick={() => onAsk(choice.title)}
                >
                  <span className="block font-semibold">{choice.title}</span>
                  <span className="block text-xs" style={{ color: "var(--dt-text-secondary)" }}>
                    {choice.summary}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}

        {reply.features.length > 0 && (
          <ul className="mt-3 space-y-3">
            {reply.features.map((feature) => (
              <li key={feature.id}>
                <p className="mb-1 text-xs" style={{ color: "var(--dt-text-secondary)" }}>
                  {feature.description}
                </p>
                <OpenButton feature={feature} busy={busy} onOpen={onOpen} />
              </li>
            ))}
          </ul>
        )}

        {(reply.article_id || reply.destinations.length > 0) && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {reply.destinations.map((feature) => (
              <OpenButton key={feature.id} feature={feature} busy={busy} onOpen={onOpen} />
            ))}
            {reply.article_id && (
              <Link
                href={articleHref(reply.article_id, reply.block_id)}
                onClick={onFollowLink}
                className="flex min-h-11 items-center rounded-md border px-3 text-sm font-semibold focus-visible:outline-2"
                style={border}
              >
                View full guide
                <span className="sr-only">: {reply.article_title}</span>
              </Link>
            )}
            <TourButtons tourIds={reply.tour_ids} onStart={onStartTour} />
          </div>
        )}
      </Bubble>

      {reply.follow_ups.length > 0 && (
        <Suggestions label="You could also ask" items={reply.follow_ups} disabled={busy} onPick={onAsk} />
      )}
    </div>
  );
}
