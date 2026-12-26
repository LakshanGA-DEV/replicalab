"use client";

import { AlertTriangle, Beaker, BookOpen, Check, CheckCheck, Copy, ExternalLink, FileText, GitFork, HelpCircle, Layers, LineChart, Maximize2, SlidersHorizontal, SquareStack, Triangle, X, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import type { S } from "@/lib/api";
import { place, type Board, type SpecField, type Stage } from "@/lib/board";
import { ago, axisEnd, between, difference, duration, metric, modelName, percent, pValue, value, when, words } from "@/lib/format";
import type { Comparison } from "./charts";
import { cx, Digest, More, Panel, Status, Table, Tabs } from "./ui";

export type Decision = { id: string; outcome: string; rationale: string; audit_verdict: string; comparisons: Comparison[]; experiment_id: string; experiment_number: number; criteria: { label: string; state: string; level: string }[] };

const mood: Record<string, string> = { REPRODUCED: "var(--good)", PARTIALLY_REPRODUCED: "var(--amber)", NOT_REPRODUCED: "var(--bad)", BLOCKED: "var(--sky)" };
const seal: Record<string, LucideIcon> = { REPRODUCED: Check, PARTIALLY_REPRODUCED: Triangle, NOT_REPRODUCED: X, BLOCKED: AlertTriangle };

export function Verdict({ outcome, text, className, full, children }: { outcome?: string; text: string; className?: string; full?: boolean; children?: ReactNode }) {
  const color = mood[outcome ?? ""] ?? "var(--idle)";
  const Icon = seal[outcome ?? ""] ?? HelpCircle;
  return (
    <section aria-label="Reproducibility status" className={cx("verdict flex items-center gap-4 px-5 py-4", className)} style={{ "--mood": color } as React.CSSProperties}>
      <span aria-hidden className="grid size-11 shrink-0 place-items-center rounded-full border-[3px]" style={{ borderColor: color, color }}><Icon size={22} strokeWidth={3} /></span>
      <div className="min-w-0">
        <p className="text-sm">Reproducibility Status</p>
        <p className="text-xl leading-tight font-bold tracking-wide uppercase" style={{ color }}>{outcome ? words(outcome) : "Open"}</p>
        <p className={full ? "mt-1 max-w-[72ch] text-sm" : "mt-0.5 line-clamp-4 text-xs text-mist"} title={full ? undefined : text}>{text}</p>
        {children}
      </div>
    </section>
  );
}

const short = (name: string) => name.replace(/\s*\(.*\)$/, "").replace("Area under the ROC curve", "ROC-AUC");

export function MetricCard({ c }: { c: Comparison }) {
  const good = c.state === "PASSED";
  return (
    <section aria-label={c.label} className="panel min-w-0 px-4 py-3.5">
      <p className="truncate text-[0.8125rem]" title={c.label}>{short(c.label)}</p>
      <p className="tnum mt-1 text-2xl leading-tight font-semibold">{c.summary ? metric(c.summary.mean, c.is_fraction) : "—"}</p>
      <p className={cx("tnum mt-1.5 flex items-center gap-1.5 text-[0.8125rem] font-medium", c.difference === null ? "text-slate" : good ? "text-good" : "text-coral")} title={`Published: ${metric(c.published, c.is_fraction)}`}>
        {c.difference === null ? "Not measured" : <><Triangle size={11} aria-hidden strokeWidth={2.4} />{difference(c.difference, c.is_fraction)}<span className="sr-only"> against the published {metric(c.published, c.is_fraction)}</span></>}
      </p>
    </section>
  );
}

export function ConfidenceCard({ c }: { c: Comparison }) {
  const ci = c.summary?.ci;
  const margin = c.margin ?? c.tolerance;
  const low = Math.min(c.published - margin, ci?.[0] ?? c.published);
  const high = Math.max(c.published + margin, ci?.[1] ?? c.published);
  const at = (v: number) => `${8 + ((v - low) / (high - low || 1)) * 84}%`;
  return (
    <section aria-label="Confidence interval" className="panel min-w-0 px-4 py-3.5">
      <p className="truncate text-[0.8125rem]">Confidence ({percent(c.summary?.confidence ?? 0.95, 0)} CI)</p>
      <p className="tnum mt-1.5 text-[1.0625rem] leading-tight font-semibold whitespace-nowrap max-sm:text-sm">{ci ? `${metric(ci[0], c.is_fraction)} – ${metric(ci[1], c.is_fraction)}` : "Needs two runs"}</p>
      {ci && c.summary ? (
        <div role="img" aria-label={`Interval of the mean ${short(c.label)}. The published value is ${metric(c.published, c.is_fraction)}.`} className="relative mt-3.5 h-3">
          <span className="absolute inset-x-[4%] top-1/2 h-px bg-[var(--axis)]" />
          <span className="absolute top-1/2 h-[3px] -translate-y-1/2 bg-teal" style={{ left: at(ci[0]), width: `calc(${at(ci[1])} - ${at(ci[0])})` }} />
          {ci.map((v) => <span key={v} className="absolute top-0 h-3 w-[2px] bg-teal" style={{ left: at(v) }} />)}
          <span className="absolute top-0 h-3 w-[2.5px] bg-coral" style={{ left: at(c.published) }} />
          <span className="absolute top-1/2 size-2.5 -translate-1/2 rounded-full bg-teal ring-2 ring-surface" style={{ left: at(c.summary.mean) }} />
        </div>
      ) : null}
    </section>
  );
}

const Line = ({ k, children }: { k: string; children: ReactNode }) => (
  <div className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-2 border-b border-line py-[0.4375rem] last:border-0"><dt className="text-mist">{k}</dt><dd className="min-w-0 break-words">{children}</dd></div>
);

export function Summary({ paper, board, root, v }: { paper: { title: string; authors: string[]; year: number | null } | null; board: Board; root: string; v: Decision | null }) {
  const field = (key: string) => board.specification?.fields.find((f) => f.key === key)?.value;
  const first = v?.comparisons[0];
  const d = board.dataset;
  return (
    <Panel title="Project Summary" icon={FileText}>
      <dl className="space-y-3 text-[0.8125rem]">
        <div className="grid grid-cols-[4rem_minmax(0,1fr)] gap-3"><dt className="text-mist">Paper</dt><dd>{paper ? <Link className="hover:underline" href={`${root}/paper`}>{paper.title || "Being read"}</Link> : "Not added yet"}</dd></div>
        {paper?.authors.length ? <div className="grid grid-cols-[4rem_minmax(0,1fr)] gap-3"><dt className="text-mist">Authors</dt><dd>{paper.authors[0]}{paper.authors.length > 1 ? " et al." : ""}{paper.year ? <span className="ml-3 border-l border-line-strong pl-3">{paper.year}</span> : null}</dd></div> : null}
        {board.source ? <div className="grid grid-cols-[4rem_minmax(0,1fr)] gap-3"><dt className="text-mist">Source</dt><dd className="min-w-0">{board.source.url ? <a className="source inline-flex max-w-full items-center gap-2" href={board.source.url} target="_blank" rel="noreferrer"><span className="truncate">{board.source.label}</span><ExternalLink size={14} aria-hidden className="shrink-0 text-mist" /></a> : board.source.label}</dd></div> : null}
      </dl>
      <h3 className="mt-5 mb-1 border-b border-line pb-2 text-sm font-semibold">Key Details</h3>
      <dl className="text-[0.8125rem]">
        <Line k="Task">{field("task") ? words(String(field("task"))) : "Not stated"}</Line>
        <Line k="Dataset">{d ? <Link className="hover:underline" href={`${root}/datasets`}>{d.name}</Link> : field("dataset_name") ? String(field("dataset_name")) : "Not attached"}</Line>
        <Line k="Model">{field("model") ? modelName(String(field("model"))) : "Not settled"}</Line>
        {first ? <><Line k={`Reported ${short(first.label).length < 9 ? short(first.label) : "value"}`}><span className="tnum">{metric(first.published, first.is_fraction)}</span></Line>
          <Line k={`Reproduced ${short(first.label).length < 5 ? short(first.label) : ""}`}><span className="tnum">{metric(first.summary?.mean, first.is_fraction)}</span></Line></> : <Line k="Targets">{board.specification?.metrics.length ? `${board.specification.metrics.length} published values` : board.specification?.results ? `${board.specification.results} results found` : "None yet"}</Line>}
      </dl>
    </Panel>
  );
}

const dot = { done: "bg-good text-[var(--on-mark)]", current: "live-dot border-2 border-teal bg-surface text-teal", problem: "bg-bad text-[var(--on-mark)]", todo: "border-2 border-line-strong bg-surface text-slate" };

const brief: Record<string, string> = { Ingested: "Ingest", Analysed: "Check", Configured: "Config", Provisioned: "Setup", Running: "Run", Evaluating: "Eval", Completed: "Done" };

export function Workflow({ stages, logs }: { stages: Stage[]; logs?: string }) {
  return (
    <Panel title="Experiment Workflow" action={logs ? <Link href={logs} className="inline-flex h-8 items-center rounded-md border border-line-strong bg-raised/60 px-3 text-[0.8125rem] hover:border-coral">View Logs</Link> : null}>
      <ol className="grid grid-cols-7 pt-1">
        {stages.map((s, i) => {
          const next = stages[i + 1];
          return (
            <li key={s.label} className="relative min-w-0 text-center">
              {next ? <span aria-hidden className={cx("absolute top-[0.6875rem] left-1/2 h-0.5 w-full", s.state === "done" && next.state !== "todo" ? "bg-good/70" : "bg-line-strong")} /> : null}
              <Link href={s.link} className="group relative block px-0.5">
                <span className={cx("mx-auto grid size-6 place-items-center rounded-full", dot[s.state])}>{s.state === "done" ? <Check size={14} strokeWidth={3.2} aria-hidden /> : s.state === "problem" ? <X size={14} strokeWidth={3.2} aria-hidden /> : <span aria-hidden className="size-1.5 rounded-full bg-current" />}</span>
                <span className="mt-1.5 block truncate text-2xs group-hover:underline sm:text-[0.8125rem]"><span className="sm:hidden" aria-hidden>{brief[s.label] ?? s.label}</span><span className="max-sm:sr-only">{s.label}</span><span className="sr-only"> ({s.state})</span></span>
                <span className="tnum block truncate text-2xs text-slate max-sm:hidden sm:text-xs">{s.seconds !== null ? duration(s.seconds) : s.label === "Completed" && s.note ? when(s.note).split(",")[0] : s.note}</span>
              </Link>
            </li>
          );
        })}
      </ol>
    </Panel>
  );
}

type Pair = { label: string; full?: string; a: number; b: number };

/** Two shares beside each other for every row, from zero, with the value on each bar. */
export function Pairs({ rows, names, digits = 3 }: { rows: Pair[]; names: [string, string]; digits?: number }) {
  const max = axisEnd(Math.max(0, ...rows.flatMap((r) => [r.a, r.b])));
  const steps = [0, 0.25, 0.5, 0.75, 1].map((s) => s * max);
  const text = (v: number) => (digits ? v.toFixed(digits) : percent(v, 0));
  return (
    <div className="grid grid-cols-[2.25rem_minmax(0,1fr)] gap-x-1">
      <div aria-hidden className="tnum relative h-52 text-right text-2xs text-mist">{steps.map((s) => <span key={s} className="absolute right-1.5 translate-y-1/2" style={{ bottom: `${(s / max) * 100}%` }}>{digits ? s.toFixed(max > 0.1 ? 2 : 3) : percent(s, 0)}</span>)}</div>
      <div className="relative h-52 border-b border-[var(--axis)]" role="img" aria-label={rows.map((r) => `${r.full ?? r.label}: ${names[0]} ${percent(r.a)}, ${names[1]} ${percent(r.b)}`).join(". ")}>
        {steps.slice(1).map((s) => <span key={s} aria-hidden className="absolute inset-x-0 h-px bg-[var(--grid)]" style={{ bottom: `${(s / max) * 100}%` }} />)}
        <div className="absolute inset-0 grid" style={{ gridTemplateColumns: `repeat(${rows.length}, minmax(0, 1fr))` }}>
          {rows.map((r) => (
            <div key={r.label} className="flex h-full items-end justify-center gap-0.5">
              {([["bg-coral", r.a, names[0]], ["bg-teal", r.b, names[1]]] as const).map(([color, v, name]) => (
                <span key={name} title={`${r.full ?? r.label}, ${name}: ${percent(v)}`} className={cx("relative w-[34%] max-w-10 rounded-t", color)} style={{ height: `${Math.max(0.6, (v / max) * 100)}%` }}><span className={cx("tnum absolute left-1/2 -translate-x-1/2 text-[0.625rem] sm:text-2xs", v / max > 0.93 ? "top-1 font-semibold text-[var(--on-bar)]" : "-top-4")}>{text(v)}</span></span>
              ))}
            </div>))}
        </div>
      </div>
      <span />
      <div aria-hidden className="grid pt-1.5 text-center text-2xs sm:text-xs" style={{ gridTemplateColumns: `repeat(${rows.length}, minmax(0, 1fr))` }}>{rows.map((r) => <span key={r.label} className="truncate px-0.5">{r.label}</span>)}</div>
    </div>
  );
}
export const PairKey = ({ names }: { names: [string, string] }) => <>{names.map((n, i) => <span key={n} className="inline-flex items-center gap-1.5"><span aria-hidden className={cx("size-2.5 rounded-full", i ? "bg-teal" : "bg-coral")} />{n}</span>)}</>;

export function PairedBars({ rows }: { rows: Comparison[] }) {
  const shares = rows.filter((r) => r.is_fraction && r.summary).slice(0, 6);
  const [table, setTable] = useState(false);
  return (
    <Panel title="Metric Comparison" action={<span className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs"><PairKey names={["Published (paper)", "Reproduced (ours)"]} />{shares.length ? <button type="button" className="link font-medium" aria-expanded={table} onClick={() => setTable(!table)}>{table ? "Chart" : "Table"}</button> : null}</span>}>
      {!shares.length ? <p className="text-mist">The bars appear when an experiment has been compared with the paper.</p> : table ? (
        <div className="-mx-5"><Table dense label="Published and reproduced results" head={["Metric", { text: "Published", right: true }, { text: "Reproduced", right: true }, { text: "Difference", right: true }]}>{shares.map((r) => <tr key={r.metric}><td>{r.label}</td>{[metric(r.published, true), metric(r.summary!.mean, true), difference(r.difference, true)].map((t, i) => <td key={i} className="tnum text-right">{t}</td>)}</tr>)}</Table></div>
      ) : <Pairs names={["Published", "Reproduced"]} rows={shares.map((r) => ({ label: short(r.label), full: r.label, a: r.published, b: r.summary!.mean }))} />}
    </Panel>
  );
}

export function Checks({ v, root }: { v: Decision | null; root: string }) {
  const order = { FAILED: 0, NOT_EVALUABLE: 1, PASSED: 2 } as Record<string, number>;
  const rows = [...(v?.criteria ?? [])].sort((a, b) => (order[a.state] ?? 1) - (order[b.state] ?? 1)).slice(0, 7);
  const passed = v?.criteria.filter((c) => c.state === "PASSED").length ?? 0;
  return (
    <Panel title="Verification Result" note={v ? <Link className="link" href={`${root}/verification`}>{passed} of {v.criteria.length} checks passed</Link> : undefined}>
      {v ? (
        <ul>{rows.map((c) => (
          <li key={c.label} className="flex items-center gap-2.5 border-b border-line py-[0.4375rem] text-[0.8125rem] last:border-0">
            <span className={cx("grid size-4 shrink-0 place-items-center rounded-full", c.state === "PASSED" ? "bg-good text-[var(--on-mark)]" : c.state === "FAILED" ? "bg-bad text-[var(--on-mark)]" : "bg-idle text-[var(--on-mark)]")}>{c.state === "PASSED" ? <Check size={11} strokeWidth={3.4} aria-hidden /> : c.state === "FAILED" ? <X size={11} strokeWidth={3.4} aria-hidden /> : <HelpCircle size={11} aria-hidden />}</span>
            <span className="min-w-0 flex-1 leading-snug">{c.label}</span>
            {c.state === "PASSED" ? <CheckCheck size={15} className="shrink-0 text-good" aria-label="passed" /> : <span className={cx("text-xs", c.state === "FAILED" ? "text-bad" : "text-idle")}>{c.state === "FAILED" ? "Failed" : "Open"}</span>}
          </li>))}</ul>
      ) : <p className="text-mist">Every check is listed here after the first completed experiment.</p>}
    </Panel>
  );
}

/* --- The study as a wheel: the paper's parts around the project --- */

type Spoke = { label: string; detail: string; icon: LucideIcon; tone: "coral" | "amber" | "teal"; x: number; y: number; link: string };
const tones = { coral: "border-coral/80 text-coral", amber: "border-amber/80 text-amber", teal: "border-teal/80 text-teal" };

export function spokes(board: Board, paper: { authors: string[]; year: number | null; title: string } | null, v: Decision | null, root: string): Spoke[] {
  const fields = board.specification?.fields ?? [];
  const show = (key: string) => { const f = fields.find((x) => x.key === key); return f ? value(f.value) : ""; };
  const join = (...parts: string[]) => parts.filter(Boolean).slice(0, 2).join(", ") || "Not stated";
  const settings = fields.filter((f) => f.key.startsWith("hp.") || ["learning_rate", "batch_size", "epochs"].includes(f.key)).slice(0, 2).map((f) => `${f.label}=${value(f.value)}`);
  const first = v?.comparisons[0];
  const family = paper?.authors[0]?.split(" ").at(-1);
  return [
    { label: "Dataset", detail: board.dataset ? `${board.dataset.name} v${board.dataset.version}` : show("dataset_name") || "Not attached", icon: SquareStack, tone: "teal", x: 50, y: 9, link: `${root}/datasets` },
    { label: "Preprocessing", detail: join(show("normalization") && words(show("normalization")), show("missing_values") && words(show("missing_values")), show("encoding")), icon: Layers, tone: "amber", x: 83, y: 26, link: `${root}/methodology` },
    { label: "Model", detail: show("model") ? modelName(show("model")) : "Not settled", icon: GitFork, tone: "teal", x: 85, y: 52, link: `${root}/methodology` },
    { label: "Hyperparameters", detail: settings.join(", ") || "Not stated", icon: SlidersHorizontal, tone: "amber", x: 77, y: 84, link: `${root}/methodology` },
    { label: "Evaluation", detail: v ? v.comparisons.map((c) => short(c.label)).slice(0, 3).join(", ") : board.specification?.metrics.map(words).slice(0, 3).join(", ") || "No target chosen", icon: LineChart, tone: "teal", x: 24, y: 85, link: `${root}/verification` },
    { label: "Results", detail: first ? `${metric(first.published, first.is_fraction)} (paper) ${metric(first.summary?.mean, first.is_fraction)} (ours)` : `${board.specification?.results ?? 0} published values`, icon: Beaker, tone: "amber", x: 15, y: 56, link: `${root}/verification` },
    { label: "Paper", detail: family ? `${family}${paper!.authors.length > 1 ? " et al." : ""}${paper!.year ? ` (${paper!.year})` : ""}` : paper?.title || "Not added yet", icon: FileText, tone: "coral", x: 19, y: 26, link: `${root}/paper` },
  ];
}

export function Wheel({ name, items, root }: { name: string; items: Spoke[]; root?: string }) {
  return (
    <Panel title="Methodology Knowledge Graph" warm className="flex flex-col [&>div]:flex [&>div]:flex-1" action={root ? <Link href={`${root}/graph`} aria-label="Open the whole graph" className="grid size-8 place-items-center rounded-md border border-line-strong text-mist hover:text-ink"><Maximize2 size={15} aria-hidden /></Link> : null}>
      <div className="@container relative mx-auto min-h-[23rem] w-full max-w-[40rem] flex-1">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden className="absolute inset-0 size-full">
          {items.map((s) => <path key={s.label} d={`M50 52 Q ${50 + (s.x - 50) * 0.35} ${s.y + (52 - s.y) * 0.25} ${s.x} ${s.y}`} fill="none" stroke={`var(--${s.tone})`} strokeWidth="1.6" strokeOpacity="0.75" vectorEffect="non-scaling-stroke" />)}
        </svg>
        <div className="absolute top-[52%] left-1/2 grid aspect-square w-[22%] max-w-36 -translate-1/2 place-items-center rounded-full border-[3px] border-coral bg-[radial-gradient(circle,rgb(var(--glow)/0.3),transparent_80%),linear-gradient(var(--surface),var(--surface))] p-1.5 text-center shadow-[0_0_28px_-4px_rgb(var(--glow)/0.75)]">
          <span className="min-w-0"><BookOpen size={20} aria-hidden className="mx-auto mb-1 text-coral" /><span className="line-clamp-2 text-xs leading-tight font-medium break-words">{short(name) || name}</span></span>
        </div>
        <ul>
          {items.map(({ icon: Icon, ...s }) => (
            <li key={s.label} className="absolute w-[39%] max-w-48 -translate-1/2" style={{ left: `${Math.min(80.5, Math.max(19.5, s.x))}%`, top: `${s.y}%` }}>
              <Link href={s.link} title={`${s.label}: ${s.detail}`} className={cx("lift flex items-center gap-1.5 rounded-full border-[1.5px] bg-surface px-2.5 py-2 @max-sm:justify-center @max-sm:text-center", tones[s.tone])}>
                <Icon size={17} aria-hidden className="shrink-0 @max-sm:hidden" />
                <span className="min-w-0"><span className={cx("block truncate font-semibold text-ink", s.label.length > 13 ? "text-2xs tracking-tight" : "text-xs")}>{s.label}</span><span className="line-clamp-3 text-2xs leading-tight break-words text-mist">{s.detail}</span></span>
              </Link>
            </li>))}
        </ul>
      </div>
    </Panel>
  );
}

/* --- What was read from the paper --- */

const main = (f: SpecField) => f.key.startsWith("hp.") || ["model", "test_fraction", "cross_validation", "optimizer", "learning_rate", "batch_size", "epochs", "normalization", "seeds"].includes(f.key);
const PlaceTag = ({ children }: { children: ReactNode }) => <span className="shrink-0 rounded border border-line-strong bg-raised px-1.5 py-0.5 text-2xs whitespace-nowrap text-mist">{children}</span>;

export function Methodology({ board, root }: { board: Board; root: string }) {
  const [tab, setTab] = useState<"method" | "evidence" | "tables" | "figures">("method");
  const fields = board.specification?.fields ?? [];
  const shown = [...fields.filter((f) => f.key === "model"), ...fields.filter((f) => main(f) && f.key !== "model")].slice(0, 5);
  const quotes = fields.filter((f) => f.quote);
  const row = "flex items-center gap-3 border-b border-line px-3 py-[0.5625rem] text-[0.8125rem] last:border-0";
  const none = (text: string) => <p className="px-3 py-4 text-mist">{text}</p>;
  return (
    <Panel title="Paper Evidence & Methodology" icon={BookOpen} action={<More href={`${root}/methodology`}>All</More>}>
      <Tabs label="Read from the paper" value={tab} onChange={setTab} items={[{ value: "method", label: "Extracted Methodology" }, { value: "evidence", label: `Evidence (${quotes.length})` }, { value: "tables", label: `Tables (${board.parts.tables.length})` }, { value: "figures", label: `Figures (${board.parts.figures.length})` }]} />
      <div className="tile mt-3 overflow-hidden">
        {tab === "method" ? (shown.length ? <ul>{shown.map((f) => (
          <li key={f.key} className={row}><span aria-hidden className="grid size-6 shrink-0 place-items-center rounded border border-amber/50 text-amber"><Layers size={13} /></span><span className="flex min-w-0 flex-1 flex-col sm:flex-row sm:gap-3"><span className="w-32 shrink-0 truncate max-sm:text-xs max-sm:text-mist" title={f.label}>{f.label}</span><span className="min-w-0 flex-1 truncate" title={value(f.value)}>{f.key === "model" ? modelName(String(f.value)) : f.key === "normalization" ? words(String(f.value)) : f.key.endsWith("_fraction") ? percent(Number(f.value), 0) : value(f.value)}</span></span><PlaceTag>{place(f.page, f.location)}</PlaceTag></li>))}</ul> : none("Nothing has been read yet."))
        : tab === "evidence" ? (quotes.length ? <ul className="max-h-60 overflow-y-auto" tabIndex={0} aria-label="Quotes">{quotes.slice(0, 12).map((f) => <li key={f.key} className="border-b border-line px-3 py-2 text-[0.8125rem] last:border-0"><p className="flex items-center justify-between gap-3"><span className="font-medium">{f.label}</span><PlaceTag>{place(f.page, f.location)}</PlaceTag></p><p className="mt-0.5 line-clamp-2 text-xs text-mist">{f.quote}</p></li>)}</ul> : none("No quotes yet."))
        : (() => { const list = tab === "tables" ? board.parts.tables : board.parts.figures; return list.length ? <ul className="max-h-60 overflow-y-auto" tabIndex={0} aria-label={words(tab)}>{list.map((p, i) => <li key={i} className={row}><span className="min-w-0 flex-1 truncate" title={p.title}>{p.title}</span>{p.note ? <span className="text-xs text-slate">{p.note}</span> : null}<PlaceTag>p. {p.page}</PlaceTag></li>)}</ul> : none(`The paper has no ${tab} that could be read.`); })()}
      </div>
    </Panel>
  );
}

const Row = ({ k, children }: { k: string; children: ReactNode }) => <div className="flex items-center justify-between gap-3 border-b border-line py-[0.4375rem] last:border-0"><dt className="shrink-0 text-mist">{k}</dt><dd className="min-w-0 truncate text-right">{children}</dd></div>;
const Badge = ({ good, children }: { good: boolean; children: ReactNode }) => <p className={cx("mt-3 inline-flex max-w-full items-center gap-2 rounded-full border px-3 py-1 text-[0.8125rem] font-medium", good ? "border-good/40 bg-good/12 text-good" : "border-amber/45 bg-amber/10 text-amber")}>{good ? <Check size={14} strokeWidth={3} aria-hidden /> : <AlertTriangle size={14} aria-hidden />}<span className="truncate">{children}</span></p>;
const Out = ({ href, children }: { href: string; children: ReactNode }) => <a href={href} target="_blank" rel="noreferrer" className="source inline-flex max-w-full items-center gap-1.5"><span className="truncate">{children}</span><ExternalLink size={13} aria-hidden className="shrink-0 text-mist" /></a>;
const host = (url: string) => { try { return new URL(url).host.replace(/^www\./, ""); } catch { return url; } };

export function Provenance({ d, root }: { d: Board["dataset"]; root: string }) {
  const warnings = d?.checks.filter((c) => ["WARNING", "DETECTED"].includes(c.state)).length ?? 0;
  return (
    <Panel title="Dataset Provenance" action={d ? <More href={`${root}/datasets`}>Open</More> : null}>
      {d ? <><dl className="tile px-3 text-[0.8125rem]">
        <Row k="Dataset"><span title={d.name}>{d.name}</span></Row><Row k="Version">v{d.version}{d.label ? ` (${d.label})` : ""}</Row>
        <Row k="Source">{d.url ? <Out href={d.url}>{host(d.url)}</Out> : words(d.provider)}</Row><Row k="Records"><span className="tnum">{d.rows.toLocaleString("en-US")}</span></Row><Row k="Features"><span className="tnum">{d.features}</span></Row>
        <Row k="License">{d.license || "Not stated"}</Row><Row k="Checksum"><span className="inline-flex items-center gap-1.5"><Digest value={d.digest} length={10} /><Copy size={12} aria-hidden className="text-slate" /></span></Row>
      </dl><Badge good={!warnings}>{warnings ? `${warnings} leakage warning${warnings === 1 ? "" : "s"}` : "Dataset checked and linked"}</Badge></> : <p className="text-mist">No data yet. <Link className="link" href={`${root}/datasets`}>Attach the dataset</Link></p>}
    </Panel>
  );
}

export function Code({ r, root }: { r: Board["repository"]; root: string }) {
  return (
    <Panel title="Repository Details" action={r ? <More href={`${root}/repository`}>Open</More> : null}>
      {r ? <><dl className="tile px-3 text-[0.8125rem]">
        <Row k="Repository">{r.url ? <Out href={r.url}>{r.url.replace(/^https?:\/\//, "")}</Out> : <span title={r.name}>{r.name}</span>}</Row>
        <Row k={r.commit ? "Commit" : "Archive"}><span className="inline-flex items-center gap-1.5"><Digest value={r.commit || r.digest} length={7} /><Copy size={12} aria-hidden className="text-slate" /></span></Row>
        {r.branch ? <Row k="Branch">{r.branch}</Row> : null}<Row k="Language">{r.language || "Unknown"}</Row><Row k="Files"><span className="tnum">{r.files}</span></Row><Row k="Added">{when(r.added).split(",")[0]}</Row>
      </dl>{r.compared ? <Badge good={!r.mismatches}>{r.mismatches ? `${r.mismatches} difference${r.mismatches === 1 ? "" : "s"} from the paper` : "Code matches methodology"}</Badge> : null}</> : <p className="text-mist">No code yet. The experiment can also be rebuilt from the paper. <Link className="link" href={`${root}/repository`}>Attach a repository</Link></p>}
    </Panel>
  );
}

export function Runs({ list, root, current }: { list: S<"ExperimentCard">[]; root: string; current?: string }) {
  const label = list.find((e) => e.primary_label)?.primary_label;
  return (
    <Panel title={`Experiment Runs (${list.length})`} action={<More href={`${root}/experiments`}>View All</More>} flush>
      {list.length ? (
        <div className="px-1.5 pb-3 [&_td]:!px-2 [&_th]:!px-2"><Table dense label="Experiments of this project" head={["Run", "Configuration", ...(label ? [{ text: short(label), right: true }] : []), "Status", { text: "Duration", right: true }]}>
          {list.slice(0, 5).map((e) => (
            <tr key={e.id} className={cx("[&_td]:align-middle", e.id === current && "[&_td]:bg-teal/8 [&_td]:shadow-[inset_0_1px_0_var(--teal),inset_0_-1px_0_var(--teal)] [&_td:first-child]:rounded-l-md [&_td:first-child]:shadow-[inset_1px_1px_0_var(--teal),inset_0_-1px_0_var(--teal)] [&_td:last-child]:rounded-r-md [&_td:last-child]:shadow-[inset_-1px_1px_0_var(--teal),inset_0_-1px_0_var(--teal)]")}>
              <td><Link href={`${root}/experiments/${e.id}`} className="tnum rounded border border-line-strong bg-raised px-1.5 py-0.5 font-mono text-xs hover:border-coral">#{String(e.number).padStart(3, "0")}</Link></td>
              <td className="min-w-32"><span className="line-clamp-2 leading-snug" title={e.name}>{e.name}</span></td>
              {label ? <td className="tnum text-right">{metric(e.primary_value, e.primary_is_fraction)}</td> : null}
              <td><Status plain state={e.state} /></td><td className="tnum text-right whitespace-nowrap">{e.started_at ? between(e.started_at, e.finished_at) : "—"}</td>
            </tr>))}
        </Table></div>
      ) : <p className="px-5 pb-5 text-mist">No experiment yet. <Link className="link" href={`${root}/experiments/new`}>Plan the first one</Link></p>}
    </Panel>
  );
}

/** The bell curve that belongs to the measured mean and standard deviation, with each run below it. */
export function Density({ c }: { c: Comparison | undefined }) {
  const s = c?.summary;
  const std = s?.std ?? 0;
  if (!c || !s) return <Panel title="Confidence & Statistical Verification"><p className="text-mist">Mean, spread and interval appear after the first comparison.</p></Panel>;
  const values = c.runs.map((r) => r.value).filter((x): x is number => x !== null);
  const reach = Math.max(std * 3.4, Math.abs(c.published - s.mean) + std * 0.8, (s.ci ? (s.ci[1] - s.ci[0]) / 2 : 0) * 1.25, 1e-6);
  const [W, H, base] = [220, 142, 118];
  const x = (t: number) => ((t - s.mean + reach) / (2 * reach)) * (W - 24) + 12;
  const curve = std > 0 ? Array.from({ length: 81 }, (_, i) => { const t = s.mean - reach + (i / 80) * 2 * reach; return [x(t), base - Math.exp(-(((t - s.mean) / std) ** 2) / 2) * 92] as const; }) : [];
  const line = curve.map(([a, b], i) => `${i ? "L" : "M"}${a.toFixed(1)} ${b.toFixed(1)}`).join("");
  const test = c.difference_test?.ok ? `p ${pValue(c.difference_test.p_value).replace(/^(?=\d)/, "= ")}` : "No test possible";
  const names = [-0.72, 0, 0.72].map((k) => s.mean + k * reach).filter((t) => !c.is_fraction || (t >= 0 && t <= 1));
  return (
    <Panel title="Confidence & Statistical Verification">
      <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
        <div className="tile p-3 text-[0.8125rem]">
          <p className="whitespace-nowrap">{short(c.label)} <span className="text-mist">(n = {s.n})</span></p>
          <p className="tnum mt-1.5 text-2xl font-semibold">{metric(s.mean, c.is_fraction)}</p>
          <p className="tnum mt-1 text-xs text-teal">{s.ci ? <>{percent(s.confidence, 0)} CI: <span className="whitespace-nowrap">[{metric(s.ci[0], c.is_fraction)}, {metric(s.ci[1], c.is_fraction)}]</span></> : "One run has no interval"}</p>
          <p className="tnum mt-2.5 text-mist">σ = {s.std === null ? "—" : s.std.toFixed(4)}</p>
          <p className="tnum mt-1 whitespace-nowrap text-mist">{test}</p>
        </div>
        <figure className="min-w-0">
          <figcaption className="mb-1 space-y-0.5 text-xs sm:text-right"><span className="mr-3 inline-flex items-center gap-1.5 sm:mr-0 sm:flex sm:justify-end"><span aria-hidden className="size-2 rounded-full bg-teal" />Reproduced (μ = {metric(s.mean, c.is_fraction)})</span><span className="inline-flex items-center gap-1.5 sm:flex sm:justify-end"><span aria-hidden className="h-0 w-3 border-t-2 border-dashed border-coral" />Published ({metric(c.published, c.is_fraction)})</span></figcaption>
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${values.length} runs around ${metric(s.mean, c.is_fraction)}, published ${metric(c.published, c.is_fraction)}`} className="mx-auto block h-auto w-full max-w-sm">
            <defs><linearGradient id="bell" x1="0" y1="0" x2="0" y2="1"><stop stopColor="var(--teal)" stopOpacity="0.55" /><stop offset="1" stopColor="var(--teal)" stopOpacity="0.12" /></linearGradient></defs>
            {curve.length ? <><path d={`${line}L${W - 12} ${base}L12 ${base}Z`} fill="url(#bell)" /><path d={line} fill="none" stroke="var(--teal)" strokeWidth="2" /></> : null}
            <line x1="12" x2={W - 12} y1={base} y2={base} stroke="var(--axis)" />
            <line x1={x(s.mean)} x2={x(s.mean)} y1="26" y2={base} stroke="var(--teal)" strokeDasharray="3 3" />
            <line x1={x(c.published)} x2={x(c.published)} y1="14" y2={base} stroke="var(--coral)" strokeWidth="2" strokeDasharray="5 3" />
            {values.map((t, i) => <circle key={i} cx={x(t)} cy={base} r="3" fill="var(--teal)" stroke="var(--surface)"><title>{`Run ${i + 1}: ${metric(t, c.is_fraction)}`}</title></circle>)}
            {names.map((t) => <text key={t} x={x(t)} y={base + 18} textAnchor="middle" fontSize="11" fill="var(--mist)">{c.is_fraction ? percent(t, 1) : t.toPrecision(3)}</text>)}
          </svg>
          <p className="text-2xs text-slate">Normal curve drawn from the mean and σ. The dots are the runs.</p>
        </figure>
      </div>
    </Panel>
  );
}

export function Trail({ events, root }: { events: Board["events"]; root: string }) {
  return (
    <Panel title="Audit Trail" action={<More href={`${root}/audit`}>View All</More>}>
      <ol>{events.map((e, i) => {
        const done = /verif|complet|approv|reproduc/i.test(e.action);
        return (
          <li key={e.id} className="relative flex gap-3 pb-3 text-[0.8125rem] last:pb-0">
            {i < events.length - 1 ? <span aria-hidden className="absolute top-4 bottom-0 left-[7px] w-px bg-amber/50" /> : null}
            <span aria-hidden className={cx("relative mt-0.5 grid size-[0.9375rem] shrink-0 place-items-center rounded-full", done ? "bg-good text-[var(--on-mark)]" : "border-2 border-amber bg-surface")}>{done ? <Check size={10} strokeWidth={4} /> : <span className="size-1 rounded-full bg-amber" />}</span>
            <span className="min-w-0"><span className="line-clamp-2 leading-snug break-words">{e.summary}</span><time className="text-xs text-slate" dateTime={e.at} title={when(e.at)}>{ago(e.at)}</time></span>
          </li>);
      })}</ol>
    </Panel>
  );
}
