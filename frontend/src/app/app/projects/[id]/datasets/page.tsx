"use client";

import { Plus } from "lucide-react";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Bars, Histogram } from "@/components/charts";
import { FileDrop, Split } from "@/components/project-parts";
import { Button, Digest, Empty, Facts, Field, Input, Load, Notice, Num, PageHeader, Panel, Select, Status, Table, Tabs, Tag } from "@/components/ui";
import { api, message, type S } from "@/lib/api";
import { bytes, compact, percent, when, words } from "@/lib/format";
import { useApi, useProject, useSend } from "@/lib/hooks";

type D = S<"DatasetVersionOut">;
type Column = { name: string; dtype: string; kind: string; missing: number; unique: number; mean?: number; std?: number; min?: number; median?: number; max?: number; histogram?: { counts: number[]; edges: number[] }; top?: { value: string; count: number }[] };
type Analysis = { task: string; checks: { key: string; label: string; state: string; explanation: string }[]; class_distribution?: { label: string; count: number; share: number }[] };

function AddDataset({ id, done }: { id: string; done: () => void }) {
  const [how, setHow] = useState<"upload" | "huggingface" | "url" | "kaggle">("upload");
  const [file, setFile] = useState<File | null>(null);
  const [form, setForm] = useState({ name: "", target: "", license: "", source_url: "", attribution: "", reference: "", file: "" });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const send = useSend(() => {
    if (how === "upload") {
      const data = new FormData();
      data.set("file", file!);
      for (const k of ["name", "target", "license", "source_url", "attribution"] as const) data.set(k, form[k]);
      return api(`/projects/${id}/datasets/upload`, { form: data });
    }
    return api(`/projects/${id}/datasets/import`, { json: { provider: how, reference: form.reference, file: form.file, target: form.target, license: form.license } });
  }, { text: "Dataset added and checked.", then: done, quiet: true });
  return (
    <Panel title="Add a dataset" note="CSV, TSV or Parquet. The file is stored unchanged under its checksum.">
      <Tabs label="Source" value={how} onChange={setHow} items={[{ value: "upload", label: "Upload" }, { value: "huggingface", label: "Hugging Face" }, { value: "url", label: "Direct link" }, { value: "kaggle", label: "Kaggle" }]} />
      <form className="mt-5 space-y-4" onSubmit={(e: FormEvent) => { e.preventDefault(); send.mutate(); }}>
        {how === "upload" ? <FileDrop label="Data file" accept=".csv,.tsv,.parquet,.txt" hint="Up to 50 MB" file={file} onFile={setFile} />
          : <Field label={how === "url" ? "Link to the file" : "Dataset"} hint={how === "huggingface" ? "For example scikit-learn/iris" : how === "kaggle" ? "Kaggle files cannot be imported directly. You see the license here, then download the file from Kaggle and upload it." : "A public https link to a CSV, TSV or Parquet file"}>{(p) => <Input {...p} required minLength={3} value={form.reference} onChange={set("reference")} />}</Field>}
        <div className="grid gap-4 sm:grid-cols-2">
          {how === "upload" ? <Field label="Name">{(p) => <Input {...p} value={form.name} onChange={set("name")} placeholder="Taken from the file name" />}</Field> : null}
          {how === "huggingface" ? <Field label="File in the dataset" hint="Optional if there is only one">{(p) => <Input {...p} value={form.file} onChange={set("file")} />}</Field> : null}
          <Field label="Target column" hint="Can be chosen later">{(p) => <Input {...p} value={form.target} onChange={set("target")} />}</Field>
          {how === "upload" || how === "url" ? <Field label="License" hint="For example CC-BY-4.0">{(p) => <Input {...p} value={form.license} onChange={set("license")} />}</Field> : null}
          {how === "upload" ? <Field label="Where it comes from">{(p) => <Input {...p} value={form.source_url} onChange={set("source_url")} placeholder="https://" />}</Field> : null}
        </div>
        {send.error ? <Notice tone="bad">{message(send.error)}</Notice> : null}
        <div className="flex justify-end"><Button type="submit" tone="primary" busy={send.isPending} disabled={how === "upload" && !file}>{how === "kaggle" ? "Look up" : "Add dataset"}</Button></div>
      </form>
    </Panel>
  );
}

function Preview({ project, version }: { project: string; version: string }) {
  const query = useApi<{ columns: string[]; rows: string[][] }>(`/projects/${project}/datasets/${version}/preview?rows=15`);
  return <Load query={query}>{(p) => <Table dense label="First rows" head={p.columns}>{p.rows.map((r, i) => <tr key={i}>{r.map((v, k) => <td key={k} className="tnum font-mono text-xs whitespace-nowrap">{v || <span className="text-slate">empty</span>}</td>)}</tr>)}</Table>}</Load>;
}

function Detail({ d, project, editable }: { d: D; project: string; editable: boolean }) {
  const [target, setTarget] = useState("");
  const [tab, setTab] = useState<"columns" | "rows">("columns");
  const choose = useSend(() => api(`/projects/${project}/datasets/${d.id}/target`, { json: { target } }), { text: "A new dataset version was made with this target." });
  const analysis = d.analysis as unknown as Analysis;
  const columns = (d.profile as unknown as { columns: Column[]; missing_cells: number }).columns;
  const found = analysis.checks.filter((c) => c.state === "WARNING" || c.state === "DETECTED");
  return (
    <Split aside={
      <>
        <Panel title="Source">
          <Facts items={[["Provider", words(d.provider)], ["License", d.license || "Not stated"], ["Use", <Status key="l" plain state={d.license_note.state ?? "UNKNOWN"} />], ["Added", when(d.created_at)], ["File", d.filename], ["Size", bytes(d.size)], ["SHA-256", <Digest key="d" value={d.digest} />], ["Version", d.label || d.version]]} />
          <p className="mt-3 text-xs text-slate">{d.license_note.text}{d.attribution ? ` ${d.attribution}` : ""}</p>
          {d.source_url ? <a className="link mt-2 block text-[0.8125rem] break-all" href={d.source_url} target="_blank" rel="noreferrer">{d.source_url}</a> : null}
        </Panel>
        {editable ? (
          <Panel title="Target column" note="Leakage checks depend on it.">
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); choose.mutate(); }}>
              <Select aria-label="Target column" value={target || d.target} onChange={(e) => setTarget(e.target.value)}>{d.target ? null : <option value="">Choose a column</option>}{columns.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}</Select>
              <Button type="submit" small busy={choose.isPending} disabled={!target || target === d.target}>Use this column</Button>
            </form>
          </Panel>
        ) : null}
      </>
    }>
      {!d.target ? <Notice tone="ask" title="Choose the target column">An experiment needs to know what to predict.</Notice> : null}
      <Panel title="Does it match the paper?" action={d.compatible === null ? <Status state="NOT_EVALUABLE" label="Cannot be decided" /> : <Status state={d.compatible ? "MATCH" : "MISMATCH"} />}><p className="text-mist">{d.compatibility}</p></Panel>
      <Panel title="Leakage and quality checks" note={found.length ? `${found.length} ${found.length === 1 ? "check needs" : "checks need"} your attention.` : "No problems found. These checks cannot prove that a dataset is free of leakage."} flush>
        <ul>{analysis.checks.map((c) => <li key={c.key} className="grid gap-x-4 gap-y-1 border-t border-line px-5 py-3 sm:grid-cols-[13rem_minmax(0,1fr)_auto] sm:items-start"><span className="font-medium">{c.label}</span><span className="text-mist">{c.explanation}</span><Status plain state={c.state} /></li>)}</ul>
      </Panel>
      {analysis.class_distribution?.length ? <Bars title={`Classes of ${d.target}`} note={`${d.rows.toLocaleString("en-US")} rows`} rows={analysis.class_distribution.slice(0, 12).map((c) => ({ label: c.label, value: c.share, hint: `${c.count} rows` }))} format={(n) => percent(n, 1)} /> : null}
      <Panel title="Contents" flush>
        <div className="px-5"><Tabs label="Contents" value={tab} onChange={setTab} items={[{ value: "columns", label: `Columns (${columns.length})` }, { value: "rows", label: "First rows" }]} /></div>
        {tab === "rows" ? <Preview project={project} version={d.id} /> : (
          <Table label="Columns" head={["Column", "Type", { text: "Missing", right: true }, { text: "Distinct", right: true }, { text: "Mean", right: true }, { text: "Range", right: true }, "Distribution"]}>
            {columns.map((c) => <tr key={c.name}><td className="font-medium">{c.name} {c.name === d.target ? <Tag tone="magenta">Target</Tag> : null}</td><td className="text-mist">{c.kind}</td><Num>{c.missing || "—"}</Num><Num>{c.unique}</Num><Num>{c.mean !== undefined ? compact(c.mean) : "—"}</Num><Num>{c.min !== undefined && c.max !== undefined ? `${compact(c.min)} – ${compact(c.max)}` : "—"}</Num><td>{c.histogram ? <Histogram name={c.name} counts={c.histogram.counts} edges={c.histogram.edges} /> : <span className="text-xs text-slate">{c.top?.slice(0, 3).map((t) => t.value).join(", ") ?? "—"}</span>}</td></tr>)}
          </Table>
        )}
      </Panel>
    </Split>
  );
}

export default function DatasetsPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useProject(id);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState("");
  const query = useApi<D[]>(`/projects/${id}/datasets`);
  return (
    <Load query={query} rows={8}>{(all) => {
      const d = all.find((x) => x.id === open) ?? all[0];
      return (
        <>
          <PageHeader title={d ? <span className="flex flex-wrap items-center gap-3">{d.name}{d.is_synthetic ? <Tag tone="orange">Synthetic</Tag> : null}</span> : "Datasets"} note={d ? `${d.rows.toLocaleString("en-US")} rows, ${d.columns} columns` : "The data the experiment runs on."}
            actions={<>{all.length > 1 ? <Select aria-label="Dataset version" className="!w-auto" value={d?.id} onChange={(e) => setOpen(e.target.value)}>{all.map((x) => <option key={x.id} value={x.id}>{x.name}, version {x.version}{x.target ? ` (${x.target})` : ""}</option>)}</Select> : null}{can("edit") && d ? <Button icon={Plus} onClick={() => setAdding(!adding)}>{adding ? "Close" : "Add a dataset"}</Button> : null}</>} />
          <div className="space-y-5">
            {(adding || !d) && can("edit") ? <AddDataset id={id} done={() => { setAdding(false); setOpen(""); }} /> : null}
            {d ? <Detail key={d.id} d={d} project={id} editable={can("edit")} /> : can("edit") ? null : <Empty title="No dataset yet">A researcher has to add one.</Empty>}
          </div>
        </>
      );
    }}</Load>
  );
}
