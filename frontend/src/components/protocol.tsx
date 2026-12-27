"use client";

import { useQuery } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { useState } from "react";
import { api, message, type S } from "@/lib/api";
import type { Protocol } from "@/lib/config";
import { compact, metric, percent, words } from "@/lib/format";
import { useApi, useMetrics, useSend } from "@/lib/hooks";
import { Button, Checkbox, Dialog, Digest, Empty, Facts, Field, Input, LinkButton, Load, Notice, Num, Select, Table, Textarea } from "./ui";

const conditions: [string, string][] = [["dataset_identity", "Same dataset"], ["split_match", "Same data split"], ["preprocessing_match", "Same preprocessing"], ["model_match", "Same model"], ["hyperparameters_match", "Same hyperparameters"], ["seed_policy", "Compatible seeds"]];
type Suggestion = { metrics: Protocol["metrics"]; skipped: { metric: string; reason: string }[]; results_seen: boolean };

export function ProtocolFacts({ p, project }: { p: S<"ProtocolOut">; project: string }) {
  const d = p.definition as unknown as Protocol;
  const names = useMetrics(project);
  const allowed = (t: Protocol["metrics"][number]) => `${t.mode === "two_sided" ? "±" : "not worse by more than "}${t.tolerance_kind === "relative" ? percent(t.tolerance, 1) : names.isFraction(t.metric) ? `${compact(t.tolerance * 100)} pp` : compact(t.tolerance)}`;
  return (
    <>
      {p.results_seen ? <div className="mb-4"><Notice>These criteria were written after results of this project were known. The report says so.</Notice></div> : null}
      <div className="-mx-5"><Table label={`Criteria of protocol version ${p.version}`} head={["Metric", { text: "Published", right: true }, "Allowed difference", "Role"]}>{d.metrics.map((t) => <tr key={t.metric}><td className="font-medium">{names.name(t.metric)}</td><Num className="text-coral">{metric(t.published_value, names.isFraction(t.metric))}</Num><td>{allowed(t)}</td><td>{t.required ? "Required" : <span className="text-slate">Optional</span>}</td></tr>)}</Table></div>
      <div className="mt-3"><Facts items={[["Runs needed", d.required_runs], ["Method must match in", conditions.filter(([k]) => d.conditions.includes(k)).map(([, l]) => l.replace("Same ", "")).join(", ") || "nothing"], ["Confidence level", percent(d.confidence_level, 1)], ["Equivalence test", d.equivalence_required ? "Required" : "Reported only"], ["Correction for several tests", words(d.correction)], ["SHA-256", <Digest key="d" value={p.digest} />]]} /></div>
      {d.notes ? <p className="mt-3 text-mist">{d.notes}</p> : null}
    </>
  );
}

type Advice = { metric: string; std: number | null; source: string; runs: number | null; too_many: boolean; limit: number };

/** Says before the experiment how many runs the chosen tolerance needs. */
function RunsAdvice({ project, metrics, current, use }: { project: string; metrics: Protocol["metrics"]; current: number; use: (n: number) => void }) {
  const names = useMetrics(project);
  const valid = metrics.filter((t) => t.required && t.tolerance > 0);
  const query = useQuery({ queryKey: ["runs", project, JSON.stringify(valid)], enabled: valid.length > 0, retry: false, placeholderData: (old) => old, queryFn: () => api<Advice[]>(`/projects/${project}/protocols/runs`, { json: { metrics: valid } }) });
  const known = query.data?.filter((a) => a.std) ?? [];
  if (!known.length) return null;
  const hard = known.find((a) => a.too_many);
  const most = known.reduce((a, b) => ((b.runs ?? 0) > (a.runs ?? 0) ? b : a));
  const spread = (a: Advice) => (names.isFraction(a.metric) ? `${compact(a.std! * 100)} points` : compact(a.std!));
  if (hard) return <Notice title={`More than ${hard.limit} runs would be needed`}>{names.name(hard.metric)} varies by {spread(hard)} between runs of {hard.source}. That is too much to notice a gap as small as this tolerance. Allow a larger one, or read the decision with care.</Notice>;
  return <Notice tone="idle" title={`${most.runs} runs fit this tolerance`} action={most.runs !== current ? <Button small onClick={() => use(most.runs!)}>Use {most.runs}</Button> : undefined}>{names.name(most.metric)} varies by {spread(most)} between runs of {most.source}. With {most.runs} runs, a gap as large as the tolerance is noticed 8 times out of 10. Give the experiment at least as many seeds.</Notice>;
}

function Editor({ project, start, parent, runs, done, close }: { project: string; start: Suggestion; parent: S<"ProtocolOut"> | null; runs?: number; done: (p: S<"ProtocolOut">) => void; close: () => void }) {
  const names = useMetrics(project);
  const old = parent?.definition as unknown as Protocol | undefined;
  const [d, setD] = useState<Protocol>(old ?? { metrics: start.metrics, required_runs: Math.min(runs ?? 3, 5), conditions: ["dataset_identity", "split_match", "preprocessing_match", "model_match", "hyperparameters_match"], confidence_level: 0.95, alpha: 0.05, equivalence_required: false, correction: "holm", notes: "" });
  const [note, setNote] = useState("");
  const send = useSend(() => api<S<"ProtocolOut">>(`/projects/${project}/protocols`, { json: { definition: d, note, parent_id: parent?.id ?? null, lock: true } }), { quiet: true, text: "Criteria locked.", then: done });
  const patch = (i: number, p: Partial<Protocol["metrics"][number]>) => setD({ ...d, metrics: d.metrics.map((m, k) => (k === i ? { ...m, ...p } : m)) });
  const shown = (t: Protocol["metrics"][number]) => (t.tolerance_kind === "relative" || names.isFraction(t.metric) ? Number((t.tolerance * 100).toPrecision(6)) : t.tolerance);
  return (
    <Dialog wide open onClose={close} title={parent ? `Revise criteria version ${parent.version}` : "Set the criteria"} footer={<><Button tone="ghost" onClick={close}>Cancel</Button><Button tone="primary" icon={Lock} busy={send.isPending} disabled={!d.metrics.some((m) => m.required) || (parent !== null && !note.trim())} onClick={() => send.mutate()}>Lock these criteria</Button></>}>
      <div className="space-y-6">
        <p className="max-w-[64ch] text-mist">Decide now what counts as reproduced. After locking, the criteria cannot be changed. A revision becomes a new version and stays visible.</p>
        {start.results_seen ? <Notice>Results of this project are already known. The criteria will be marked as written afterwards.</Notice> : null}
        {d.metrics.length ? (
          <ul className="space-y-4">{d.metrics.map((t, i) => (
            <li key={t.metric} className="grid items-end gap-3 border-b border-line pb-4 sm:grid-cols-[1.2fr_1fr_1.3fr_auto]">
              <div><p className="font-semibold">{names.name(t.metric)}</p><p className="text-[0.8125rem] text-coral">Published {metric(t.published_value, names.isFraction(t.metric))}</p></div>
              <Field label={t.tolerance_kind === "relative" ? "Tolerance (% of the value)" : names.isFraction(t.metric) ? "Tolerance (points)" : "Tolerance"}>{(p) => <Input {...p} type="number" min={0} step="any" value={String(shown(t))} onChange={(e) => { const n = Number(e.target.value); patch(i, { tolerance: t.tolerance_kind === "relative" || names.isFraction(t.metric) ? n / 100 : n }); }} />}</Field>
              <Field label="Passes when">{(p) => <Select {...p} value={t.mode} onChange={(e) => patch(i, { mode: e.target.value as "two_sided" })}><option value="two_sided">Close to the published value</option><option value="non_inferior">Not worse than published</option></Select>}</Field>
              <span className="pb-2.5"><Checkbox label="Required" checked={t.required} onChange={(e) => patch(i, { required: e.target.checked })} /></span>
            </li>))}</ul>
        ) : <Notice tone="bad" title="No published target" action={<LinkButton small href={`/app/projects/${project}/methodology`}>Choose targets</LinkButton>}>Tick the published results to reproduce in the methodology, then come back.</Notice>}
        {start.skipped.length ? <Notice>Left out: {start.skipped.map((s) => `${s.metric} (${s.reason})`).join(", ")}</Notice> : null}
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Completed runs needed" hint={runs ? `This experiment has ${runs}.` : undefined}>{(p) => <Input {...p} type="number" min={1} max={50} value={d.required_runs} onChange={(e) => setD({ ...d, required_runs: Number(e.target.value) })} />}</Field>
          <Field label="Confidence level (%)">{(p) => <Input {...p} type="number" min={80} max={99.9} step="any" value={Number((d.confidence_level * 100).toPrecision(5))} onChange={(e) => setD({ ...d, confidence_level: Number(e.target.value) / 100 })} />}</Field>
          <Field label="Correction for several tests">{(p) => <Select {...p} value={d.correction} onChange={(e) => setD({ ...d, correction: e.target.value })}><option value="holm">Holm</option><option value="benjamini-hochberg">Benjamini-Hochberg</option><option value="none">None</option></Select>}</Field>
        </div>
        <RunsAdvice project={project} metrics={d.metrics} current={d.required_runs} use={(n) => setD({ ...d, required_runs: n })} />
        <fieldset><legend className="mb-2 text-[0.8125rem] font-medium">The method must match the paper in</legend><div className="grid gap-2.5 sm:grid-cols-3">{conditions.map(([k, l]) => <Checkbox key={k} label={l} checked={d.conditions.includes(k)} onChange={(e) => setD({ ...d, conditions: e.target.checked ? [...d.conditions, k] : d.conditions.filter((x) => x !== k) })} />)}</div></fieldset>
        <Checkbox label="Require statistical equivalence" hint="The mean alone is not enough. The confidence interval has to lie inside the tolerance as well. Needs at least three runs." checked={d.equivalence_required} onChange={(e) => setD({ ...d, equivalence_required: e.target.checked })} />
        {parent ? <Field label="Why do you revise the criteria?">{(p) => <Textarea {...p} rows={2} required value={note} onChange={(e) => setNote(e.target.value)} />}</Field> : null}
        <Field label="Notes" hint="Optional. Explain the tolerance, for example.">{(p) => <Textarea {...p} rows={2} maxLength={4000} value={d.notes} onChange={(e) => setD({ ...d, notes: e.target.value })} />}</Field>
        {send.error ? <Notice tone="bad">{message(send.error)}</Notice> : null}
      </div>
    </Dialog>
  );
}

export function ProtocolDialog({ project, parent = null, runs, done, close }: { project: string; parent?: S<"ProtocolOut"> | null; runs?: number; done: (p: S<"ProtocolOut">) => void; close: () => void }) {
  const query = useApi<Suggestion>(`/projects/${project}/protocols/suggestion`, { staleTime: 60_000 });
  if (query.data) return <Editor project={project} start={query.data} parent={parent} runs={runs} done={done} close={close} />;
  return <Dialog open onClose={close} title="Set the criteria"><Load query={query}>{() => <Empty title="" />}</Load></Dialog>;
}
