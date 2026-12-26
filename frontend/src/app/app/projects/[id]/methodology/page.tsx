"use client";

import { Check, Pencil, Plus } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Comments, EvidenceQuote, Reviews, Split } from "@/components/project-parts";
import { EditResults, PublishedResults } from "@/components/published-results";
import { Button, Checkbox, cx, Dialog, Empty, Field, IconButton, Input, LinkButton, Load, Notice, PageHeader, Panel, Select, Status, Textarea } from "@/components/ui";
import { api, ApiError, type S } from "@/lib/api";
import { value, when } from "@/lib/format";
import { useApi, useProject, useSend } from "@/lib/hooks";

type F = S<"FieldOut">;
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

export default function MethodologyPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useProject(id);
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
      const smaller = unclear.filter((f) => !problems.some((p) => p.field === f.key));
      return (
        <>
          <PageHeader title="Methodology" note="What the paper says about the experiment. Nothing is filled in silently."
            actions={editable && !m.approved_at ? <Button tone="primary" icon={Check} busy={approve.isPending} onClick={() => approve.mutate(m.id)}>Approve version {m.version}</Button> : m.approved_at ? <Status state="APPROVED" label={`Version ${m.version} approved`} /> : null} />
          <Split aside={
            <>
              <Panel title="Versions"><ol className="space-y-3">{versions.data?.map((v) => <li key={v.id}><button type="button" aria-pressed={v.id === m.id} onClick={() => setVersion(v.id)} className="w-full text-left aria-pressed:[&_b]:text-[var(--coral-text)]"><span className="flex items-center justify-between gap-2"><b className="font-semibold">Version {v.version}</b>{v.approved_at ? <Status plain state="APPROVED" /> : null}</span><span className="block text-[0.8125rem] text-mist">{v.note}</span><span className="block text-xs text-slate">{v.author}, {when(v.created_at)}</span></button></li>)}</ol></Panel>
              {audit ? <Panel title="Automatic check" note={`${audit.quotes_checked} quotes compared with the paper, ${audit.quotes_missing} not found.`}>{audit.issues.length ? <ul className="space-y-2 text-[0.8125rem] text-mist">{audit.issues.slice(0, 12).map((i, k) => <li key={k} className="flex gap-2"><span className={cx("mt-1.5 size-1.5 shrink-0 rounded-full", i.level === "error" ? "bg-bad" : "bg-warn")} aria-hidden /><span>{i.detail}</span></li>)}</ul> : <p className="text-mist">Nothing to report.</p>}</Panel> : null}
              <Reviews project={id} type="methodology" subject={m.id} />
              <Comments project={id} type="methodology" subject={m.id} />
            </>
          }>
            {!m.is_latest ? <Notice tone="idle" title="This is an earlier version" action={<Button small onClick={() => setVersion("latest")}>Show the latest</Button>}>Earlier versions cannot be changed.</Notice> : null}
            {problems.length ? <Notice tone="bad" title={problems.length === 1 ? "Solve this before planning an experiment" : `Solve these ${problems.length} points before planning an experiment`}><ul className="mt-1 list-disc space-y-1 pl-4">{problems.map((p) => <li key={p.field + p.detail}>{p.detail}</li>)}</ul></Notice> : null}
            {smaller.length ? <Notice tone="ask" title={`${smaller.length} more ${smaller.length === 1 ? "value needs" : "values need"} your decision`}>The paper gives more than one possible value for {smaller.map((f) => f.label.toLowerCase()).join(", ")}.</Notice> : null}
            <PublishedResults key={m.id} project={id} results={m.results} editable={editable} busy={revise.isPending} edit={() => { revise.reset(); setEditing("results"); }}
              save={(targets) => revise.mutate({ base_id: m.id, changes: [], results: null, targets, note: "Chose the results to reproduce." })} />
            {revise.error && !editing ? <Notice tone="bad">{revise.error instanceof Error ? revise.error.message : null}</Notice> : null}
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
                          {f.state === "USER_SUPPLIED" && f.paper_value !== null && text(f.paper_value) !== text(f.value) ? <span className="block text-xs text-coral">The paper says {value(f.paper_value)}</span> : null}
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
          {editing === "results" ? <EditResults project={id} results={m.results} close={() => setEditing(null)} busy={revise.isPending} error={revise.error} save={(results) => revise.mutate({ base_id: m.id, changes: [], results, targets: null, note: "Changed the published results." })} />
            : editing === "parameter" ? <AddParameter close={() => setEditing(null)} busy={revise.isPending} error={revise.error} save={(c) => revise.mutate({ base_id: m.id, changes: [c], results: null, targets: null, note: `Added ${c.key.slice(3)}.` })} />
            : editing ? <EditField field={editing} close={() => setEditing(null)} busy={revise.isPending} error={revise.error} save={(c) => revise.mutate({ base_id: m.id, changes: [c], results: null, targets: null, note: `Changed: ${editing.label.toLowerCase()}.` })} /> : null}
        </>
      );
    }}</Load>
  );
}
