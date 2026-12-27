"use client";

import { FileInput, Plus } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { FileDrop, Split } from "@/components/project-parts";
import { Button, Checkbox, cx, Digest, Empty, Facts, Field, Input, Load, Notice, PageHeader, Panel, Select, Status, Table, Tag } from "@/components/ui";
import { api, message, type S } from "@/lib/api";
import { bytes, value, when } from "@/lib/format";
import { useApi, useProject, useSend } from "@/lib/hooks";

type R = S<"SnapshotOut">;
type Row = { key: string; label: string; paper: unknown; code: unknown; state: string; evidence: { file: string; line: number; code: string }[] };
type Comparison = { rows?: Row[]; mismatches?: number; matches?: number; missing_components?: { component: string; why: string }[]; unpinned_dependencies?: string[]; methodology_version?: number };
type Inspection = { files: { path: string; size: number; roles: string[] }[]; entrypoints: string[]; imports: string[]; leaks: { file: string; line: number; why: string; code: string }[]; risks: { file: string; line: number; what: string }[]; dependencies: { name: string; constraint: string; file: string }[]; models: { name: string; file: string; line: number }[]; unparsed: string[] };

function AddRepository({ id, done }: { id: string; done: () => void }) {
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const link = useSend(() => api(`/projects/${id}/repositories/github`, { json: { url } }), { text: "Repository pinned and inspected.", then: done, quiet: true });
  const upload = useSend(() => { const form = new FormData(); form.set("file", file!); return api(`/projects/${id}/repositories/upload`, { form }); }, { text: "Archive stored and inspected.", then: done, quiet: true });
  const error = link.error ?? upload.error;
  return (
    <Panel title="Add the authors' code" note="The code is read, never executed here. It runs only in the sandbox, after your approval.">
      <div className="grid gap-6 md:grid-cols-2">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); link.mutate(); }}>
          <Field label="GitHub repository" hint="A link to a branch, tag or commit works too. The exact commit is stored.">{(p) => <Input {...p} required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/owner/name" />}</Field>
          <Button type="submit" tone="primary" className="w-full" busy={link.isPending}>Pin and inspect</Button>
        </form>
        <div className="space-y-3">
          <FileDrop label="Source archive" accept=".zip,application/zip" hint="ZIP archive up to 50 MB" file={file} onFile={setFile} />
          <Button className="w-full" disabled={!file} busy={upload.isPending} onClick={() => upload.mutate()}>Store and inspect</Button>
        </div>
      </div>
      {error ? <div className="mt-4"><Notice tone="bad">{message(error)}</Notice></div> : null}
    </Panel>
  );
}

function Source({ project, snapshot, path, line, close }: { project: string; snapshot: string; path: string; line: number; close: () => void }) {
  const query = useApi<S<"FileOut">>(`/projects/${project}/repositories/${snapshot}/file?path=${encodeURIComponent(path)}`);
  return (
    <Panel title={<span className="font-mono text-sm">{path}</span>} action={<Button small tone="ghost" onClick={close}>Close</Button>} flush>
      <Load query={query}>{(f) => (
        <pre tabIndex={0} aria-label={`Source of ${path}`} className="max-h-[34rem] overflow-auto border-t border-line bg-void py-3 font-mono text-xs leading-relaxed">
          {f.text.split("\n").map((t, i) => <div key={i} ref={i + 1 === line ? (el) => { if (el?.parentElement) el.parentElement.scrollTop = el.offsetTop - el.parentElement.offsetTop - 120; } : undefined} className={cx("flex gap-4 px-4", i + 1 === line && "bg-coral/20")}><span className="w-9 shrink-0 text-right text-slate select-none">{i + 1}</span><code className="whitespace-pre text-mist">{t || " "}</code></div>)}
        </pre>)}</Load>
    </Panel>
  );
}

/** Settings that the paper leaves open and the code answers with exactly one value. */
function FillGaps({ rows, sure, snapshot, project }: { rows: Row[]; sure: string[]; snapshot: string; project: string }) {
  // Only what a training script or a configuration file says is ticked from the start.
  const [chosen, setChosen] = useState(rows.filter((r) => sure.includes(r.evidence[0]?.file ?? "")).map((r) => r.key));
  const [saved, setSaved] = useState(0);
  const picked = chosen.filter((k) => rows.some((r) => r.key === k));
  const send = useSend(() => api<S<"MethodologyOut">>(`/projects/${project}/repositories/${snapshot}/adopt`, { json: { keys: picked } }), { then: (m) => setSaved(m.version) });
  if (saved) return <Notice tone="good" title={`Saved as methodology version ${saved}`} action={<Link className="link" href={`/app/projects/${project}/methodology`}>Check and approve it</Link>}>Each value carries the file and the line it comes from.</Notice>;
  if (!rows.length) return null;
  return (
    <Panel title="Fill gaps in the paper" icon={FileInput} note="The paper does not state these settings, but the authors' code does. Take over what you trust. It becomes a new version for you to approve.">
      <ul className="grid gap-x-6 gap-y-3 sm:grid-cols-2">{rows.map((r) => <li key={r.key}><Checkbox checked={chosen.includes(r.key)} onChange={(e) => setChosen(e.target.checked ? [...chosen, r.key] : chosen.filter((k) => k !== r.key))} label={<>{r.label} <span className="tnum text-teal">{value(r.code).replaceAll("_", " ")}</span></>} hint={<span className="font-mono">{r.evidence[0]?.file}:{r.evidence[0]?.line}</span>} /></li>)}</ul>
      <Button tone="primary" className="mt-5" busy={send.isPending} disabled={!picked.length} onClick={() => send.mutate()}>{picked.length === 1 ? "Use this setting" : `Use these ${picked.length} settings`}</Button>
    </Panel>
  );
}

function Detail({ r, project, edit }: { r: R; project: string; edit: boolean }) {
  const [file, setFile] = useState<{ path: string; line: number } | null>(null);
  const c = r.comparison as Comparison;
  const n = r.inspection as unknown as Inspection;
  const open = (path: string, line = 0) => setFile({ path, line });
  const findings = [...n.leaks.map((x) => ({ kind: "Leakage", file: x.file, line: x.line, text: x.why })), ...n.risks.map((x) => ({ kind: "Risk", file: x.file, line: x.line, text: x.what }))];
  return (
    <Split aside={
      <>
        <Panel title="Snapshot"><Facts items={[["Source", r.url ? <a key="u" className="link" href={r.url} target="_blank" rel="noreferrer">GitHub</a> : "Uploaded archive"], ["Commit", r.commit_sha ? <Digest key="c" value={r.commit_sha} length={10} /> : "—"], ["Asked for", r.requested_ref || r.default_branch || "—"], ["License", r.license || "Not stated"], ["Use", <Status key="l" plain state={r.license_note.state ?? "UNKNOWN"} />], ["Files", r.file_count], ["Archive", bytes(r.size)], ["SHA-256", <Digest key="d" value={r.archive_digest} />], ["Stored", when(r.created_at)]]} /><p className="mt-3 text-xs text-slate">{r.license_note.text}</p></Panel>
        <Panel title="Dependencies">{n.dependencies.length ? <ul className="space-y-1.5">{n.dependencies.slice(0, 40).map((d) => <li key={`${d.file}${d.name}`} className="flex justify-between gap-3 font-mono text-xs"><span>{d.name}</span><span className={d.constraint ? "text-mist" : "text-warn"}>{d.constraint || "no version"}</span></li>)}</ul> : <p className="text-mist">The repository declares none.</p>}</Panel>
        <Panel title="Files"><ul className="max-h-80 space-y-1 overflow-y-auto" tabIndex={0} aria-label="Files">{n.files.map((f) => <li key={f.path}><button type="button" className="text-left font-mono text-xs break-all text-mist hover:text-ink" onClick={() => open(f.path)}>{f.path}</button>{f.roles.map((x) => <span key={x} className="ml-1.5"><Tag>{x}</Tag></span>)}</li>)}</ul></Panel>
      </>
    }>
      {c.mismatches ? <Notice tone="bad" title={`The code differs from the paper in ${c.mismatches} ${c.mismatches === 1 ? "point" : "points"}`}>Running it unchanged tests the code, not the published method. The verification says so.</Notice> : null}
      <Panel title="Paper and code" note={c.methodology_version ? `Compared with methodology version ${c.methodology_version}, by static inspection. Values set at run time are not visible here.` : "The comparison appears when a methodology exists."} flush>
        {c.rows?.length ? <Table label="Paper and code" head={["Detail", "Paper", "Code", "Where", "Result"]}>{c.rows.map((x) => <tr key={x.key}><td className="font-medium">{x.label}</td><td className="text-coral">{value(x.paper).replaceAll("_", " ")}</td><td className="text-teal">{value(x.code).replaceAll("_", " ")}</td><td>{x.evidence.slice(0, 2).map((e, i) => <button key={i} type="button" title={e.code} className="link block font-mono text-xs" onClick={() => open(e.file, e.line)}>{e.file}:{e.line}</button>)}</td><td><Status plain state={x.state} /></td></tr>)}</Table> : <p className="px-5 pb-5 text-mist">Nothing to compare.</p>}
      </Panel>
      {edit ? <FillGaps key={r.id} project={project} snapshot={r.id} sure={n.files.filter((f) => f.roles.includes("training") || f.roles.includes("configuration")).map((f) => f.path)} rows={(c.rows ?? []).filter((x) => x.state === "CODE_ONLY" && !Array.isArray(x.code) && x.evidence.length)} /> : null}
      {file ? <Source key={`${file.path}${file.line}`} project={project} snapshot={r.id} path={file.path} line={file.line} close={() => setFile(null)} /> : null}
      <Panel title="Findings" note="Leakage patterns, risky calls and missing parts.">
        {findings.length || c.missing_components?.length || c.unpinned_dependencies?.length || n.unparsed.length ? (
          <ul className="space-y-3">
            {findings.map((f, i) => <li key={i}><span className="flex flex-wrap items-center gap-2"><Status plain state="WARNING" label={f.kind} /><button type="button" className="link font-mono text-xs" onClick={() => open(f.file, f.line)}>{f.file}:{f.line}</button></span><span className="text-mist">{f.text}</span></li>)}
            {c.missing_components?.length ? <li><Status plain state="WARNING" label="Not in the repository" /><ul className="text-mist">{c.missing_components.map((m) => <li key={m.component}>{m.why}</li>)}</ul></li> : null}
            {c.unpinned_dependencies?.length ? <li><Status plain state="WARNING" label="No fixed version" /><span className="block text-mist">{c.unpinned_dependencies.join(", ")}. A later release can change the results.</span></li> : null}
            {n.unparsed.length ? <li><Status plain state="WARNING" label="Could not be read" /><span className="block text-mist">{n.unparsed.join(", ")}</span></li> : null}
          </ul>
        ) : <p className="text-mist">Nothing found.</p>}
      </Panel>
      <Panel title="Entry points">{n.entrypoints.length ? <ul className="space-y-1">{n.entrypoints.map((e) => <li key={e}><button type="button" className="link font-mono text-xs" onClick={() => open(e)}>{e}</button></li>)}</ul> : <p className="text-mist">No Python file that starts on its own was found.</p>}</Panel>
    </Split>
  );
}

export default function RepositoryPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useProject(id);
  const [adding, setAdding] = useState(false);
  const [chosen, setChosen] = useState("");
  const query = useApi<R[]>(`/projects/${id}/repositories`);
  return (
    <Load query={query} rows={8}>{(all) => {
      const r = all.find((x) => x.id === chosen) ?? all[0];
      return (
        <>
          <PageHeader title={r?.name ?? "Repository"} note={r ? r.url || "Uploaded archive" : "Compare the authors' code with the paper. This step is optional."}
            actions={<>{all.length > 1 ? <Select aria-label="Snapshot" className="!w-auto" value={r?.id} onChange={(e) => setChosen(e.target.value)}>{all.map((x) => <option key={x.id} value={x.id}>{x.name} {x.commit_sha.slice(0, 7) || when(x.created_at)}</option>)}</Select> : null}{can("edit") && r ? <Button icon={Plus} onClick={() => setAdding(!adding)}>{adding ? "Close" : "Add code"}</Button> : null}</>} />
          <div className="space-y-5">
            {(adding || !r) && can("edit") ? <AddRepository id={id} done={() => { setAdding(false); setChosen(""); }} /> : null}
            {r ? <Detail key={r.id} r={r} project={id} edit={can("edit")} /> : can("edit") ? null : <Empty title="No repository">A researcher can add one.</Empty>}
          </div>
        </>
      );
    }}</Load>
  );
}
