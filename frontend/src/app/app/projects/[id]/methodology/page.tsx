"use client";

import { Check, Pencil, Plus, Trash2 } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Comments, EvidenceQuote, Reviews, Split } from "@/components/project-parts";
import { Button, Checkbox, cx, Dialog, Empty, Field, IconButton, Input, LinkButton, Load, Notice, Num, PageHeader, Panel, Select, Status, Table, Tag, Textarea } from "@/components/ui";
import { api, ApiError, type S } from "@/lib/api";
import { compact, metric, value, when, words } from "@/lib/format";
import { useApi, useMetrics, useProject, useSend } from "@/lib/hooks";

type F = S<"FieldOut">;
type R = S<"ResultOut">;
const groups = [["research", "Research question"], ["dataset", "Data"], ["experiment", "Experiment"], ["hyperparameters", "Hyperparameters"]] as const;
const text = (v: unknown) => (v === null || v === undefined ? "" : Array.isArray(v) ? v.join(", ") : String(v));

/** Text from an input as the type the field needs. The server validates it again. */
function parse(kind: string, raw: string): unknown {
  const t = raw.trim();
  if (!t) return null;
  if (kind === "boolean") return t === "true";
  if (kind === "list") return t.split(/[,\s]+/).filter(Boolean).map((v) => (Number.isFinite(Number(v)) ? Number(v) : v));
  if (kind === "text") return t;
  if (/^-?\d+(\.\d+)?%$/.test(t)) return Number((Number(t.slice(0, -1)) / 100).toPrecision(12));
  const n = Number(t);
  return Number.isFinite(n) ? n : t;
}

function EditField({ field, close, save, busy, error }: { field: F; close: () => void; save: (c: S<"FieldChange">) => void; busy: boolean; error: unknown }) {
  const [raw, setRaw] = useState(text(field.value));
  const [why, setWhy] = useState("");
  return (
    <Dialog open onClose={close} title={field.label} footer={<><Button tone="ghost" onClick={close}>Cancel</Button><Button tone="primary" busy={busy} onClick={() => save({ key: field.key, value: parse(field.kind, raw), explanation: why })}>Save as a new version</Button></>}>
      <div className="space-y-4">
        {field.evidence ? <EvidenceQuote evidence={field.evidence} /> : <p className="text-mist">{field.explanation || "The paper does not state this value."}</p>}
        {field.alternatives.length ? <div><p className="mb-1.5 text-[0.8125rem] font-medium">Other values in the paper</p><ul className="space-y-2">{(field.alternatives as { value: unknown; quote?: string; page?: number | null; location?: string }[]).map((a, i) => <li key={i}><button type="button" className="link mb-1 font-mono text-xs" onClick={() => setRaw(text(a.value))}>Use {value(a.value)}</button>{a.quote ? <EvidenceQuote compact evidence={{ quote: a.quote, page: a.page ?? null, location: a.location ?? "" }} /> : null}</li>)}</ul></div> : null}
        <Field label="Value" hint={field.kind === "fraction" ? "0.2 or 20%" : field.kind === "list" ? "Separate values with commas" : "Leave empty if the paper does not say"}>
          {(p) => field.kind === "boolean" ? <Select {...p} value={raw} onChange={(e) => setRaw(e.target.value)}><option value="">Not stated</option><option value="true">Yes</option><option value="false">No</option></Select>
            : field.kind === "text" && raw.length > 60 ? <Textarea {...p} value={raw} onChange={(e) => setRaw(e.target.value)} /> : <Input {...p} value={raw} onChange={(e) => setRaw(e.target.value)} />}
        </Field>
        <Field label="Reason" hint="Kept with the value and shown in the report">{(p) => <Input {...p} value={why} maxLength={2000} onChange={(e) => setWhy(e.target.value)} placeholder="Stated in the supplement, table S2" />}</Field>
        {error ? <Notice tone="bad">{error instanceof Error ? error.message : null}</Notice> : null}
      </div>
    </Dialog>
  );
}

function AddParameter({ close, save, busy, error }: { close: () => void; save: (c: S<"FieldChange">) => void; busy: boolean; error: unknown }) {
  const [name, setName] = useState("");
  const [raw, setRaw] = useState("");
  const [why, setWhy] = useState("");
  return (
    <Dialog open onClose={close} title="Add a hyperparameter" footer={<><Button tone="ghost" onClick={close}>Cancel</Button><Button tone="primary" busy={busy} disabled={!/^[A-Za-z]\w*$/.test(name) || !raw.trim()} onClick={() => save({ key: `hp.${name}`, value: parse("any", raw), explanation: why })}>Save as a new version</Button></>}>
      <div className="space-y-4">
        <Field label="Name" hint="As the library writes it, for example min_samples_leaf">{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value.trim())} />}</Field>
        <Field label="Value">{(p) => <Input {...p} value={raw} onChange={(e) => setRaw(e.target.value)} />}</Field>
        <Field label="Where does it come from?">{(p) => <Input {...p} value={why} onChange={(e) => setWhy(e.target.value)} />}</Field>
        {error ? <Notice tone="bad">{error instanceof Error ? error.message : null}</Notice> : null}
      </div>
    </Dialog>
  );
}

type Draft = { id: string | null; metric: string; value: string; model: string; split: string; spread: string; spread_kind: string; is_primary: boolean };

function EditResults({ project, results, close, save, busy, error }: { project: string; results: R[]; close: () => void; save: (r: S<"ResultIn">[]) => void; busy: boolean; error: unknown }) {
  const catalogue = useMetrics(project);
  const [rows, setRows] = useState<Draft[]>(results.map((r) => ({ id: r.id, metric: r.metric, value: String(r.value), model: r.model, split: r.split, spread: r.spread === null ? "" : String(r.spread), spread_kind: r.spread_kind, is_primary: r.is_primary })));
  const set = (i: number, patch: Partial<Draft>) => setRows(rows.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const scale = (raw: string, metricKey: string) => {
    const share = raw.trim().endsWith("%");
    const n = Number(raw.replace("%", ""));
    return share && catalogue.isFraction(metricKey) ? Number((n / 100).toPrecision(12)) : n;
  };
  return (
    <Dialog wide open onClose={close} title="Published results" footer={<><Button tone="ghost" onClick={close}>Cancel</Button><Button tone="primary" busy={busy} onClick={() => save(rows.map((r) => ({ id: r.id, metric: r.metric, value: scale(r.value, r.metric), spread: r.spread ? scale(r.spread, r.metric) : null, spread_kind: r.spread_kind, model: r.model, split: r.split, is_primary: r.is_primary })))}>Save as a new version</Button></>}>
      <p className="mb-4 text-mist">Mark the rows you want to reproduce as targets. Type shares as 0.897 or 89.7%.</p>
      <ul className="space-y-4">{rows.map((r, i) => (
        <li key={r.id ?? `new${i}`} className="grid grid-cols-2 items-end gap-3 border-b border-line pb-4 sm:grid-cols-[1.4fr_1fr_1fr_1fr_auto]">
          <Field label="Metric">{(p) => <Select {...p} value={r.metric} onChange={(e) => set(i, { metric: e.target.value })}>{catalogue.list.map((m) => <option key={m.key} value={m.key}>{m.name}</option>)}</Select>}</Field>
          <Field label="Value">{(p) => <Input {...p} required inputMode="decimal" value={r.value} onChange={(e) => set(i, { value: e.target.value })} />}</Field>
          <Field label="Spread (±)">{(p) => <Input {...p} inputMode="decimal" value={r.spread} onChange={(e) => set(i, { spread: e.target.value })} />}</Field>
          <Field label="Model">{(p) => <Input {...p} value={r.model} onChange={(e) => set(i, { model: e.target.value })} />}</Field>
          <span className="flex items-center gap-2 pb-1"><Checkbox label="Target" checked={r.is_primary} onChange={(e) => set(i, { is_primary: e.target.checked })} /><IconButton label="Remove this result" icon={Trash2} onClick={() => setRows(rows.filter((_, k) => k !== i))} /></span>
        </li>))}</ul>
      <Button small className="mt-4" icon={Plus} onClick={() => setRows([...rows, { id: null, metric: "accuracy", value: "", model: "", split: "test", spread: "", spread_kind: "", is_primary: true }])}>Add a result</Button>
      {error ? <div className="mt-4"><Notice tone="bad">{error instanceof Error ? error.message : null}</Notice></div> : null}
    </Dialog>
  );
}

export default function MethodologyPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useProject(id);
  const metrics = useMetrics(id);
  const [version, setVersion] = useState("latest");
  const [editing, setEditing] = useState<F | "results" | "parameter" | null>(null);
  const [onlyOpen, setOnlyOpen] = useState(false);
  const query = useApi<S<"MethodologyOut">>(`/projects/${id}/methodologies/${version}`);
  const versions = useApi<S<"MethodologyVersionOut">[]>(`/projects/${id}/methodologies`);
  const revise = useSend((body: S<"MethodologyRevision">) => api(`/projects/${id}/methodologies/revise`, { json: body }), { text: "Saved as a new version.", quiet: true, then: () => { setEditing(null); setVersion("latest"); } });
  const approve = useSend((m: string) => api(`/projects/${id}/methodologies/${m}/approve`, { method: "POST" }), { text: "Methodology approved." });
  if (query.error instanceof ApiError && query.error.code === "no_methodology")
    return <Empty title="No methodology yet" action={<LinkButton tone="primary" href={`/app/projects/${id}/paper`}>Go to the paper</LinkButton>}>It is built from the paper. You can also enter it by hand.</Empty>;
  return (
    <Load query={query} rows={10}>{(m) => {
      const editable = can("edit") && m.is_latest;
      const unclear = m.fields.filter((f) => ["AMBIGUOUS", "CONFLICTING"].includes(f.state));
      const missing = m.fields.filter((f) => f.state === "MISSING" && f.affects_run);
      const audit = m.audit as { issues: { level: string; field: string; detail: string }[]; quotes_checked: number; quotes_missing: number } | null;
      const problems = audit?.issues.filter((i) => i.level === "error") ?? [];
      return (
        <>
          <PageHeader title="Methodology" note="What the paper says about the experiment. Nothing is filled in silently."
            actions={editable && !m.approved_at ? <Button tone="primary" icon={Check} busy={approve.isPending} onClick={() => approve.mutate(m.id)}>Approve version {m.version}</Button> : m.approved_at ? <Status state="APPROVED" label={`Version ${m.version} approved`} /> : null} />
          <Split aside={
            <>
              <Panel title="Versions"><ol className="space-y-3">{versions.data?.map((v) => <li key={v.id}><button type="button" aria-pressed={v.id === m.id} onClick={() => setVersion(v.id)} className="w-full text-left aria-pressed:[&_b]:text-[var(--violet-text)]"><span className="flex items-center justify-between gap-2"><b className="font-semibold">Version {v.version}</b>{v.approved_at ? <Status plain state="APPROVED" /> : null}</span><span className="block text-[0.8125rem] text-mist">{v.note}</span><span className="block text-xs text-slate">{v.author}, {when(v.created_at)}</span></button></li>)}</ol></Panel>
              {audit ? <Panel title="Automatic check" note={`${audit.quotes_checked} quotes compared with the paper, ${audit.quotes_missing} not found.`}>{audit.issues.length ? <ul className="space-y-2 text-[0.8125rem] text-mist">{audit.issues.slice(0, 12).map((i, k) => <li key={k} className="flex gap-2"><span className={cx("mt-1.5 size-1.5 shrink-0 rounded-full", i.level === "error" ? "bg-bad" : "bg-warn")} aria-hidden /><span>{i.detail}</span></li>)}</ul> : <p className="text-mist">Nothing to report.</p>}</Panel> : null}
              <Reviews project={id} type="methodology" subject={m.id} />
              <Comments project={id} type="methodology" subject={m.id} />
            </>
          }>
            {!m.is_latest ? <Notice tone="idle" title="This is an earlier version" action={<Button small onClick={() => setVersion("latest")}>Show the latest</Button>}>Earlier versions cannot be changed.</Notice> : null}
            {problems.length ? <Notice tone="bad" title="Solve this before planning an experiment">{problems.map((p) => p.detail).join(" ")}</Notice> : null}
            {unclear.length ? <Notice tone="ask" title={`${unclear.length} ${unclear.length === 1 ? "value needs" : "values need"} your decision`}>The paper gives more than one possible value for {unclear.map((f) => f.label.toLowerCase()).join(", ")}.</Notice> : null}
            <Panel title="Published results" note="The numbers the experiment is compared with." flush action={editable ? <Button small icon={Pencil} onClick={() => { revise.reset(); setEditing("results"); }}>Edit</Button> : null}>
              {m.results.length ? (
                <Table label="Published results" head={["Metric", { text: "Value", right: true }, "Model", "Split", "Source", ""]}>
                  {m.results.map((r) => (
                    <tr key={r.id}>
                      <td className="font-medium">{metrics.name(r.metric)}{r.ambiguity ? <span className="block text-xs font-normal text-warn">{r.ambiguity}</span> : null}</td>
                      <Num className="text-orange">{metric(r.value, metrics.isFraction(r.metric))}{r.spread !== null ? <span className="text-slate"> ± {metrics.isFraction(r.metric) ? (r.spread * 100).toFixed(2) : compact(r.spread)}</span> : null}</Num>
                      <td>{r.model || "—"}</td><td>{r.split || "—"}</td>
                      <td className="whitespace-nowrap text-mist">{r.evidence ? <span title={r.evidence.quote}>{r.evidence.page ? `Page ${r.evidence.page}, ` : ""}{r.evidence.location.split(".")[0]}</span> : words(r.state)}</td>
                      <td className="text-right">{r.is_primary ? <Tag tone="magenta">Target</Tag> : null}</td>
                    </tr>))}
                </Table>
              ) : <Empty title="No published results found" action={editable ? <Button onClick={() => { revise.reset(); setEditing("results"); }}>Enter them by hand</Button> : null}>Without a published number there is nothing to compare with. Enter the values you want to reproduce.</Empty>}
            </Panel>
            <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-lg font-semibold">Details</h2><Checkbox label={`Only what is missing or unclear (${missing.length + unclear.length})`} checked={onlyOpen} onChange={(e) => setOnlyOpen(e.target.checked)} /></div>
            {groups.map(([key, title]) => {
              const rows = m.fields.filter((f) => f.group === key && (!onlyOpen || unclear.includes(f) || missing.includes(f)));
              return rows.length || (key === "hyperparameters" && editable && !onlyOpen) ? (
                <Panel key={key} title={title} flush action={key === "hyperparameters" && editable ? <Button small icon={Plus} onClick={() => { revise.reset(); setEditing("parameter"); }}>Add</Button> : null}>
                  <ul>{rows.map((f) => (
                    <li key={f.id} className="border-t border-line px-5 py-3">
                      <div className="grid gap-x-4 gap-y-1 sm:grid-cols-[11rem_minmax(0,1fr)_auto] sm:items-start">
                        <span className="text-[0.8125rem] text-slate">{f.label}{f.affects_run && f.state === "MISSING" ? <span className="block text-xs text-warn">Affects the run</span> : null}</span>
                        <span className={cx("min-w-0 break-words", f.value === null && "text-slate")}>{f.kind === "text" ? value(f.value).replaceAll("_", " ") : value(f.value)}
                          {f.state === "USER_SUPPLIED" && f.paper_value !== null && text(f.paper_value) !== text(f.value) ? <span className="block text-xs text-orange">The paper says {value(f.paper_value)}</span> : null}
                          {f.explanation && f.state !== "MISSING" ? <span className="block text-xs text-mist">{f.explanation}</span> : null}
                          {f.evidence && text(f.value) !== f.evidence.quote ? <details className="mt-1"><summary className="text-xs text-slate hover:text-ink">Page {f.evidence.page ?? "?"}, {f.evidence.location}</summary><div className="mt-1.5"><EvidenceQuote compact evidence={f.evidence} /></div></details> : null}
                        </span>
                        <span className="flex items-center gap-1 sm:justify-end"><Status plain state={f.state} />{editable ? <IconButton label={`Change ${f.label}`} icon={Pencil} className="size-8" onClick={() => { revise.reset(); setEditing(f); }} /> : null}</span>
                      </div>
                    </li>))}</ul>
                </Panel>
              ) : null;
            })}
          </Split>
          {editing === "results" ? <EditResults project={id} results={m.results} close={() => setEditing(null)} busy={revise.isPending} error={revise.error} save={(results) => revise.mutate({ base_id: m.id, changes: [], results, note: "Changed the published results." })} />
            : editing === "parameter" ? <AddParameter close={() => setEditing(null)} busy={revise.isPending} error={revise.error} save={(c) => revise.mutate({ base_id: m.id, changes: [c], results: null, note: `Added ${c.key.slice(3)}.` })} />
            : editing ? <EditField field={editing} close={() => setEditing(null)} busy={revise.isPending} error={revise.error} save={(c) => revise.mutate({ base_id: m.id, changes: [c], results: null, note: `Changed: ${editing.label.toLowerCase()}.` })} /> : null}
        </>
      );
    }}</Load>
  );
}
