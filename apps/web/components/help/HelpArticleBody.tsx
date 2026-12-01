import type { HelpBlock, HelpControl } from "@/lib/api";
import { HelpFigureView } from "./HelpFigureView";

const CONTROL_FIELDS: [keyof HelpControl, string][] = [
  ["when", "When to use it"],
  ["who", "Who can use it"],
  ["required", "Required"],
  ["optional", "Optional"],
  ["confirmation", "Confirmation"],
  ["changes_data", "Changes data"],
  ["integration", "Connected systems"],
  ["notifies", "Emails or notifications"],
  ["reversible", "Can it be undone?"],
  ["restrictions", "Limits"],
  ["success", "If it works"],
  ["failure", "If it doesn't"],
];

const border = { borderColor: "var(--dt-border-base)" };
const secondary = { color: "var(--dt-text-secondary)" };

/** Shared by the Help Centre and the help drawer. Plain text only - never HTML. */
export function HelpArticleBody({ blocks, anchors = true }: { blocks: HelpBlock[]; anchors?: boolean }) {
  return (
    <div className="space-y-8">
      {blocks.map((block) => (
        <section
          key={block.id}
          id={anchors ? block.id : undefined}
          aria-label={block.heading ? undefined : block.kind}
          className="scroll-mt-24 text-[0.95rem] leading-relaxed"
          style={{ color: "var(--dt-text-primary)" }}
        >
          {block.heading && <h2 className="mb-3 text-lg font-semibold">{block.heading}</h2>}
          <BlockContent block={block} />
        </section>
      ))}
    </div>
  );
}

function BlockContent({ block }: { block: HelpBlock }) {
  const paragraphs = block.paragraphs.map((text) => (
    <p key={text} className="mb-2 last:mb-0">
      {text}
    </p>
  ));

  switch (block.kind) {
    case "steps":
      return (
        <ol className="space-y-3">
          {block.steps.map((step, i) => (
            <li key={step} className="flex gap-3">
              <span
                aria-hidden="true"
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-sm font-bold text-white"
                style={{ background: "#b9341b" }}
              >
                {i + 1}
              </span>
              <span className="pt-0.5">{step}</span>
            </li>
          ))}
        </ol>
      );
    case "note":
      return <div className="rounded-lg border-l-4 border-sky-600 bg-sky-50 p-4 text-sky-950">{paragraphs}</div>;
    case "warning":
      return (
        <div className="rounded-lg border-l-4 border-amber-600 bg-amber-50 p-4 text-amber-950">
          <p className="mb-1 font-semibold">Important</p>
          {paragraphs}
        </div>
      );
    case "controls":
      return (
        <div className="space-y-4">
          {block.controls.map((control) => (
            <div key={control.name} className="rounded-lg border bg-white p-4" style={border}>
              <h3 className="font-semibold">{control.name}</h3>
              <p className="mt-1">{control.what}</p>
              <dl className="mt-3 grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[11rem_1fr]">
                {CONTROL_FIELDS.filter(([field]) => control[field]).map(([field, label]) => (
                  <div key={field} className="sm:contents">
                    <dt className="font-medium" style={secondary}>
                      {label}
                    </dt>
                    <dd>{control[field]}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </div>
      );
    case "faq":
    case "troubleshooting":
      return (
        <div className="divide-y rounded-lg border bg-white" style={border}>
          {block.entries.map((entry) => (
            <details key={entry.term} className="group p-4" style={border}>
              <summary className="cursor-pointer font-medium focus-visible:outline-2">{entry.term}</summary>
              <p className="mt-2">{entry.detail}</p>
            </details>
          ))}
        </div>
      );
    case "statuses":
      return (
        <dl className="divide-y rounded-lg border bg-white" style={border}>
          {block.entries.map((entry) => (
            <div key={entry.term} className="grid gap-1 p-4 sm:grid-cols-[12rem_1fr] sm:gap-4" style={border}>
              <dt className="font-semibold">{entry.term}</dt>
              <dd>{entry.detail}</dd>
            </div>
          ))}
        </dl>
      );
    case "figure":
      return block.figure ? <HelpFigureView figure={block.figure} /> : null;
    case "diagram":
      return (
        <ol className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
          {block.stages.map((stage, i) => (
            <li key={stage} className="flex items-center gap-2">
              <span className="rounded-lg border bg-white px-3 py-2 text-sm font-medium" style={border}>
                {i + 1}. {stage}
              </span>
              {i < block.stages.length - 1 && (
                <span aria-hidden="true" className="hidden sm:inline" style={secondary}>
                  →
                </span>
              )}
            </li>
          ))}
        </ol>
      );
    default:
      return <>{paragraphs}</>;
  }
}
