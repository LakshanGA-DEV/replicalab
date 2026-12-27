"use client";

import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { PairKey, Pairs } from "@/components/board";
import { Bars } from "@/components/charts";
import { cx, Empty, Facts, Load, Notice, Num, PageHeader, Panel, Select, Status, Table } from "@/components/ui";
import type { S } from "@/lib/api";
import { duration, percent, value, when, words } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type B = S<"BenchmarkOut">;
type Score = { precision: number; recall: number; f1: number; expected: number; found: number };
type Extraction = { overall: Score; groups: Record<string, Score>; numeric_accuracy: number; quotes_in_document: number; quotes: number; titles_correct: string; conflicts_recognised: string; numeric_values: number };
type Decisions = { correct: number; scenarios: { scenario: string; title: string; expected: string; decided: string; reason: string; correct: boolean }[] };
type Data = { benchmarks: B[]; agents: { agent: string; runs: number; succeeded: number; failed: number; total_ms: number }[]; llm: { requests: number; tokens: number } };

function ExtractionResult({ all }: { all: B[] }) {
  const [id, setId] = useState("");
  const b = all.find((x) => x.id === id) ?? all.find((x) => x.split === "held-out") ?? all[0]!;
  const r = b.results as unknown as Extraction;
  const errors = b.errors as { document: string; field: string; kind: string; expected: unknown; found: unknown }[];
  return (
    <Panel title="Reading methodology from test documents" note={`${b.examples} documents, ${words(b.split).toLowerCase()} set, ${b.subject} ${b.subject_version}, ${when(b.created_at)}`} action={<Select aria-label="Evaluation" className="!h-8 !w-auto" value={b.id} onChange={(e) => setId(e.target.value)}>{all.map((x) => <option key={x.id} value={x.id}>{words(x.split)}, {when(x.created_at)}</option>)}</Select>}>
      <dl className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-4">{([["Precision", r.overall.precision, "Of the values found, how many are right"], ["Recall", r.overall.recall, "Of the values in the text, how many were found"], ["F1", r.overall.f1, "Both combined"], ["Numbers exactly right", r.numeric_accuracy, `${r.numeric_values} numbers`]] as const).map(([k, v, hint]) => <div key={k}><dt className="text-[0.8125rem] text-slate">{k}</dt><dd className="tnum font-display text-2xl font-semibold">{percent(v, 1)}</dd><dd className="text-xs text-slate">{hint}</dd></div>)}</dl>
      <Bars title="F1 for each kind of value" rows={Object.entries(r.groups).map(([k, g]) => ({ label: words(k), value: g.f1, hint: `${g.found} of ${g.expected} found` }))} format={(n) => percent(n, 1)} />
      <div className="mt-5"><Facts columns={2} items={[["Quotes found word for word", `${percent(r.quotes_in_document, 0)} of ${r.quotes}`], ["Titles correct", r.titles_correct], ["Contradictions recognised", r.conflicts_recognised]]} /></div>
      {errors.length ? <div className="-mx-5 mt-4"><Table label="Every error" head={["Document", "Field", "Error", "Expected", "Found"]}>{errors.map((e, i) => <tr key={i}><td className="font-mono text-xs">{e.document}</td><td>{e.field}</td><td>{words(e.kind)}</td><td>{value(e.expected)}</td><td>{value(e.found)}</td></tr>)}</Table></div> : null}
      <Limits list={b.limitations as string[]} />
    </Panel>
  );
}
type Papers = { overall: Score; first_run: Score; labels_right: string; settings: Record<string, number> };
const sets: Record<string, string> = { "held-out": "First random sample", fresh: "Second random sample", landmark: "Well-known papers", "fresh-2": "Third random sample", "fresh-3": "Fourth random sample" };

/** Four random samples and three well-known papers. The first run on each is the fair score, so it is shown first. */
function PaperResults({ all }: { all: B[] }) {
  const latest = ["held-out", "fresh", "landmark", "fresh-2", "fresh-3"].flatMap((split) => all.find((b) => b.split === split) ?? []);
  const errors = latest.flatMap((b) => b.errors as { document: string; field: string; kind: string; expected: unknown; found: unknown }[]);
  const result = (b: B) => b.results as unknown as Papers;
  const total = latest.reduce((n, b) => n + b.examples, 0);
  return (
    <Panel title="Reading results tables of published papers" note={`${total} machine learning papers, ${latest[0]!.subject} ${latest[0]!.subject_version}, ${when(latest[0]!.created_at)}`}>
      <p className="mb-4 max-w-[68ch] text-mist">For a paper nobody has looked at, expect the numbers of the first run on the newest sample. Precision says how many of the values found are right, recall how many of the printed values were found.</p>
      <div className="mb-6 grid gap-6 lg:grid-cols-2">{([["Recall", "recall", "Printed values that were found"], ["Precision", "precision", "Found values that are right"]] as const).map(([title, key, text]) => (
        <figure key={key} className="tile p-4"><figcaption className="mb-6 flex flex-wrap items-baseline justify-between gap-x-4 text-xs"><span><span className="text-sm font-semibold">{title}</span> <span className="text-slate">{text}</span></span><span className="flex gap-4"><PairKey names={["First run", "Now"]} /></span></figcaption>
          <Pairs digits={0} names={["first run", "now"]} rows={latest.map((b) => ({ label: b.split === "landmark" ? "Known" : `Sample ${["held-out", "fresh", "fresh-2", "fresh-3"].indexOf(b.split) + 1}`, full: sets[b.split], a: result(b).first_run[key], b: result(b).overall[key] }))} /></figure>))}</div>
      <div className="-mx-5"><Table label="Published papers" head={["Papers", { text: "Values", right: true }, { text: "Precision, first run", right: true }, { text: "Recall, first run", right: true }, { text: "Precision now", right: true }, { text: "Recall now", right: true }, { text: "Method and dataset right", right: true }]}>
        {latest.map((b) => { const r = result(b); return <tr key={b.id}><td className="font-medium">{sets[b.split] ?? b.split}, {b.examples} papers</td><Num>{r.overall.expected}</Num><Num className="text-coral">{percent(r.first_run.precision, 0)}</Num><Num className="text-coral">{percent(r.first_run.recall, 0)}</Num><Num>{percent(r.overall.precision, 0)}</Num><Num>{percent(r.overall.recall, 0)}</Num><Num>{r.labels_right}</Num></tr>; })}
      </Table></div>
      {errors.length ? <details className="mt-4"><summary className="text-[0.8125rem] text-mist hover:text-ink">{errors.length} remaining errors</summary><div className="-mx-5 mt-2"><Table label="Errors in published papers" head={["Paper", "Where", "Error", "Expected", "Found"]}>{errors.map((e, i) => <tr key={i}><td className="font-mono text-xs">{e.document}</td><td>{words(e.field)}</td><td>{words(e.kind)}</td><td>{value(e.expected)}</td><td>{value(e.found)}</td></tr>)}</Table></div></details> : null}
      <Limits list={latest[0]!.limitations as string[]} />
    </Panel>
  );
}
type Code = { overall: Score; first_run: Score };
const scripts: Record<string, string> = { "code-chosen": "Well-known scripts", "code-random": "Random sample" };

/** Settings read from public training code, again with the first run beside the present one. */
function CodeResults({ all }: { all: B[] }) {
  const latest = ["code-chosen", "code-random"].flatMap((split) => all.find((b) => b.split === split) ?? []);
  const result = (b: B) => b.results as unknown as Code;
  const errors = latest.flatMap((b) => b.errors as { document: string; field: string; kind: string; expected: unknown; found: unknown }[]);
  return (
    <Panel title="Reading settings from public code" note={`${latest.reduce((n, b) => n + b.examples, 0)} training scripts, ${latest[0]!.subject} ${latest[0]!.subject_version.split("/")[1] ?? ""}, ${when(latest[0]!.created_at)}`}>
      <p className="mb-4 max-w-[68ch] text-mist">The code is only read, never run. For a script nobody has looked at, expect the first run on the random sample.</p>
      <div className="-mx-5"><Table label="Public code" head={["Scripts", { text: "Settings", right: true }, { text: "Precision, first run", right: true }, { text: "Recall, first run", right: true }, { text: "Precision now", right: true }, { text: "Recall now", right: true }]}>
        {latest.map((b) => { const r = result(b); return <tr key={b.id}><td className="font-medium">{scripts[b.split] ?? b.split}, {b.examples} scripts</td><Num>{r.overall.expected}</Num><Num className="text-coral">{percent(r.first_run.precision, 0)}</Num><Num className="text-coral">{percent(r.first_run.recall, 0)}</Num><Num>{percent(r.overall.precision, 0)}</Num><Num>{percent(r.overall.recall, 0)}</Num></tr>; })}
      </Table></div>
      {errors.length ? <p className="mt-4 text-[0.8125rem] text-mist">Remaining: {errors.map((e) => `${e.document} (${words(e.field).toLowerCase()} ${value(e.found ?? e.expected)})`).join(", ")}.</p> : null}
      <Limits list={latest[0]!.limitations as string[]} />
    </Panel>
  );
}
type Injected = { overall: { found: number; expected: number; false_alarms: number; clean_checks: number }; groups: Record<string, { right: number; expected: number }> };

/** Known problems put into real tables, and the untouched tables as a control. */
function DatasetResults({ b }: { b: B }) {
  const r = b.results as unknown as Injected;
  return (
    <Panel title="Noticing problems in datasets" note={`${r.overall.found} of ${r.overall.expected} problems noticed, ${r.overall.false_alarms} false alarms in ${r.overall.clean_checks} checks of untouched tables, ${when(b.created_at)}`}>
      <div className="grid gap-x-10 md:grid-cols-2">{[0, 1].map((half) => { const rows = Object.entries(r.groups); const cut = Math.ceil(rows.length / 2); return <ul key={half} className="min-w-0">{rows.slice(half * cut, half * cut + cut).map(([k, g]) => <li key={k} className="flex items-baseline justify-between gap-4 border-b border-line py-2 text-[0.8125rem] last:border-0"><span className="min-w-0 text-mist">{words(k)}</span><span className={cx("tnum shrink-0", g.right < g.expected && "text-warn")}>{g.right} of {g.expected} tables</span></li>)}</ul>; })}</div>
      <Limits list={b.limitations as string[]} />
    </Panel>
  );
}
const Limits = ({ list }: { list: string[] }) => <div className="mt-5"><Notice title="What this does not show"><ul className="list-disc space-y-1 pl-4">{list.map((l) => <li key={l}>{l}</li>)}</ul></Notice></div>;

export default function Evaluation() {
  const query = useApi<Data>("/evaluation");
  return (
    <>
      <PageHeader title="Evaluation lab" note="How well ReplicaLab itself works. Only measured results are shown, with their limits." />
      <Load query={query} rows={8}>{(d) => {
        const extraction = d.benchmarks.filter((b) => b.benchmark === "Methodology extraction");
        const published = d.benchmarks.filter((b) => b.benchmark === "Published papers");
        const code = d.benchmarks.filter((b) => b.benchmark === "Public repositories");
        const data = d.benchmarks.find((b) => b.benchmark === "Dataset problems");
        const decisions = d.benchmarks.find((b) => b.benchmark === "Reproduction decisions");
        const r = decisions?.results as unknown as Decisions | undefined;
        return (
          <div className="space-y-5">
            {!d.benchmarks.length ? <div className="panel"><Empty icon={ShieldCheck} title="Nothing has been measured on this installation">Run <code className="font-mono text-ink">make evaluate</code> in the project folder.</Empty></div> : null}
            {published.length ? <PaperResults all={published} /> : null}
            {code.length ? <CodeResults all={code} /> : null}
            {data ? <DatasetResults b={data} /> : null}
            {extraction.length ? <ExtractionResult all={extraction} /> : null}
            {decisions && r ? (
              <Panel title="Deciding correctly" note={`${r.correct} of ${r.scenarios.length} controlled scenarios decided as expected, engine ${decisions.subject_version}`}>
                <div className="-mx-5"><Table label="Scenarios" head={["Scenario", "Expected", "Decided", "Reason given"]}>{r.scenarios.map((s) => <tr key={s.scenario} className={cx(!s.correct && "bg-bad/10")}><td className="min-w-48 font-medium">{s.title}</td><td><Status plain state={s.expected} /></td><td><Status plain state={s.decided} /></td><td className="min-w-64 text-mist">{s.reason}</td></tr>)}</Table></div>
                <Limits list={decisions.limitations as string[]} />
              </Panel>
            ) : null}
            <Panel title="Agents in your projects" flush>{d.agents.length ? <Table label="Agents" head={["Agent", { text: "Runs", right: true }, { text: "Succeeded", right: true }, { text: "Failed", right: true }, { text: "Average time", right: true }]}>{d.agents.map((a) => <tr key={a.agent}><td className="font-medium">{words(a.agent)}</td><Num>{a.runs}</Num><Num>{a.succeeded}</Num><Num className={a.failed ? "text-bad" : ""}>{a.failed}</Num><Num>{duration(a.total_ms / a.runs / 1000)}</Num></tr>)}</Table> : <p className="px-5 pb-5 text-mist">No agent has run yet.</p>}</Panel>
          </div>
        );
      }}</Load>
    </>
  );
}
