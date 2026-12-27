"use client";

import { Download, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Checkbox, Dialog, Empty, Field, IconButton, Input, Notice, Num, Panel, Select, Table, Tag } from "@/components/ui";
import type { S } from "@/lib/api";
import { download, toCsv } from "@/lib/csv";
import { compact, metric, words } from "@/lib/format";
import { useMetrics } from "@/lib/hooks";
import { sameTargets, search, toggleTarget, UNCLEAR } from "@/lib/results";

type R = S<"ResultOut">;
const FEW = 12;
const useNames = (project: string) => {
  const catalogue = useMetrics(project);
  return { ...catalogue, name: (key: string) => UNCLEAR[key] ?? catalogue.name(key), isFraction: (key: string) => key in UNCLEAR || catalogue.isFraction(key) };
};

function Filter({ results, query, setQuery, only, setOnly, name }: { results: { metric: string }[]; query: string; setQuery: (q: string) => void; only: string; setOnly: (m: string) => void; name: (key: string) => string }) {
  const kinds = [...new Set(results.map((r) => r.metric))];
  return (
    <div className="flex flex-wrap items-center gap-3">
      <div className="relative min-w-48 flex-1"><Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-slate" aria-hidden /><Input type="search" className="!h-9 !pl-9" aria-label="Search results" placeholder="Model, dataset or table" value={query} onChange={(e) => setQuery(e.target.value)} /></div>
      {kinds.length > 1 ? <Select aria-label="Metric shown" className="!h-9 !w-auto" value={only} onChange={(e) => setOnly(e.target.value)}><option value="">All metrics</option>{kinds.map((k) => <option key={k} value={k}>{name(k)}</option>)}</Select> : null}
    </div>
  );
}

export function PublishedResults({ project, results, editable, busy, save, edit }: { project: string; results: R[]; editable: boolean; busy: boolean; save: (targets: string[]) => void; edit: () => void }) {
  const metrics = useNames(project);
  const saved = results.filter((r) => r.is_primary).map((r) => r.id);
  const [chosen, setChosen] = useState(saved);
  const [query, setQuery] = useState("");
  const [only, setOnly] = useState("");
  const [all, setAll] = useState(false);
  const found = search(results, query, only, metrics.name).sort((a, b) => Number(b.is_primary) - Number(a.is_primary));
  const shown = all ? found : found.slice(0, FEW);
  const changed = !sameTargets(chosen, saved);
  const datasets = results.some((r) => r.dataset);
  const splits = results.some((r) => r.split);
  const saveCsv = () => download("published-results.csv", toCsv(
    ["metric", "value", "as printed", "spread", "kind of spread", "model", "dataset", "split", "page", "source", "target"],
    found.map((r) => [r.metric, r.value, r.reported_text, r.spread, r.spread_kind, r.model, r.dataset, r.split, r.evidence?.page, r.evidence?.location, r.is_primary ? "yes" : ""]),
  ));
  return (
    <Panel title="Published results" flush action={results.length ? <span className="flex gap-2"><Button small tone="ghost" icon={Download} onClick={saveCsv}>CSV</Button>{editable ? <Button small icon={Pencil} onClick={edit}>Edit</Button> : null}</span> : editable ? <Button small icon={Pencil} onClick={edit}>Edit</Button> : null}
      note={!results.length ? undefined : editable ? "Tick the numbers to reproduce, one for each metric. The experiment is compared with them." : "The experiment is compared with the targets."}>
      {!results.length ? <Empty title="No published results found" action={editable ? <Button onClick={edit}>Enter them by hand</Button> : null}>Without a published number there is nothing to compare with. Enter the values you want to reproduce.</Empty> : (
        <>
          {results.length > FEW ? <div className="px-5 pb-4"><Filter results={results} query={query} setQuery={setQuery} only={only} setOnly={setOnly} name={metrics.name} /></div> : null}
          {!saved.length && !changed ? <div className="px-5 pb-4"><Notice tone="ask" title="Choose what to reproduce">The paper reports {results.length} numbers, and it is not clear which ones matter to you.</Notice></div> : null}
          <Table label="Published results" head={["Target", "Metric", { text: "Value", right: true }, "Model", ...(datasets ? ["Dataset or column"] : []), ...(splits ? ["Split"] : []), "Source"]}>
            {shown.map((r) => (
              <tr key={r.id}>
                <td>{editable ? <input type="checkbox" className="mt-0.5 size-4 accent-[var(--coral-fill)]" checked={chosen.includes(r.id)} onChange={() => setChosen(toggleTarget(results, chosen, r.id))} aria-label={`Reproduce ${metrics.name(r.metric)} of ${[r.model, r.dataset].filter(Boolean).join(", ") || "the paper"}, ${metric(r.value, metrics.isFraction(r.metric))}`} /> : r.is_primary ? <Tag tone="amber">Target</Tag> : null}</td>
                <td className="font-medium">{metrics.name(r.metric)}{r.ambiguity && !(r.metric in UNCLEAR) ? <span className="block text-xs font-normal text-warn">{r.ambiguity}</span> : null}</td>
                <Num className="text-coral">{metric(r.value, metrics.isFraction(r.metric))}{r.spread !== null ? <span className="text-slate" title={r.spread_kind ? words(r.spread_kind) : undefined}> ± {metrics.isFraction(r.metric) ? (r.spread * 100).toFixed(2) : compact(r.spread)}</span> : null}</Num>
                <td>{r.model || "—"}</td>{datasets ? <td>{r.dataset || "—"}</td> : null}{splits ? <td>{r.split || "—"}</td> : null}
                <td className="whitespace-nowrap text-mist">{r.evidence ? <span title={r.evidence.quote}>{r.evidence.page ? `Page ${r.evidence.page}, ` : ""}{r.evidence.location.split(/[.:]/)[0]}</span> : words(r.state)}</td>
              </tr>))}
          </Table>
          {!shown.length ? <p className="px-5 py-4 text-mist" role="status">No result matches. {query || only ? <button type="button" className="link" onClick={() => { setQuery(""); setOnly(""); }}>Clear the search</button> : null}</p> : null}
          {found.length > shown.length || all && found.length > FEW ? <div className="border-t border-line px-5 py-3"><Button small tone="ghost" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${found.length}`}</Button></div> : null}
          {changed ? <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-3 border-t border-line bg-[var(--surface)] px-5 py-3" role="status"><span className="text-[0.8125rem]">{chosen.length === 1 ? "1 target chosen" : `${chosen.length} targets chosen`}</span><span className="flex gap-2"><Button small tone="ghost" onClick={() => setChosen(saved)}>Undo</Button><Button small tone="primary" busy={busy} onClick={() => save(chosen)}>Save targets</Button></span></div> : null}
        </>)}
    </Panel>
  );
}

type Draft = { id: string | null; metric: string; value: string; model: string; dataset: string; split: string; spread: string; spread_kind: string; is_primary: boolean };

export function EditResults({ project, results, close, save, busy, error }: { project: string; results: R[]; close: () => void; save: (r: S<"ResultIn">[]) => void; busy: boolean; error: unknown }) {
  const catalogue = useNames(project);
  const [rows, setRows] = useState<Draft[]>(results.map((r) => ({ id: r.id, metric: r.metric, value: String(r.value), model: r.model, dataset: r.dataset, split: r.split, spread: r.spread === null ? "" : String(r.spread), spread_kind: r.spread_kind, is_primary: r.is_primary })));
  const [query, setQuery] = useState("");
  const [only, setOnly] = useState("");
  const set = (i: number, patch: Partial<Draft>) => setRows(rows.map((r, k) => (k === i ? { ...r, ...patch } : patch.is_primary && r.metric === rows[i]!.metric ? { ...r, is_primary: false } : r)));
  const scale = (raw: string, metricKey: string) => {
    const share = raw.trim().endsWith("%");
    const n = Number(raw.replace("%", ""));
    return share && catalogue.isFraction(metricKey) ? Number((n / 100).toPrecision(12)) : n;
  };
  const invalid = rows.some((r) => !r.value.trim() || !Number.isFinite(scale(r.value, r.metric)) || !Number.isFinite(scale(r.spread || "0", r.metric)));
  // New rows stay visible, because a search would hide them while they are still empty.
  const found = search(rows.map((r, i) => ({ ...r, i, id: r.id ?? `new${i}`, evidence: null, fresh: r.id === null })), "", "", catalogue.name)
    .filter((r) => r.fresh || search([r], query, only, catalogue.name).length);
  const shown = found.filter((r, k) => r.fresh || k < 20);
  return (
    <Dialog wide open onClose={close} title="Published results" footer={<><Button tone="ghost" onClick={close}>Cancel</Button><Button tone="primary" busy={busy} disabled={invalid} onClick={() => save(rows.map((r) => ({ id: r.id, metric: r.metric, value: scale(r.value, r.metric), spread: r.spread ? scale(r.spread, r.metric) : null, spread_kind: r.spread_kind, model: r.model, dataset: r.dataset, split: r.split, is_primary: r.is_primary })))}>Save as a new version</Button></>}>
      <p className="mb-4 text-mist">Correct what was read wrongly, or add what is missing. Type shares as 0.897 or 89.7%.</p>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Button small icon={Plus} onClick={() => setRows([...rows, { id: null, metric: "accuracy", value: "", model: "", dataset: "", split: "test", spread: "", spread_kind: "", is_primary: !rows.some((r) => r.is_primary && r.metric === "accuracy") }])}>Add a result</Button>
        {results.length > FEW ? <div className="flex-1"><Filter results={rows} query={query} setQuery={setQuery} only={only} setOnly={setOnly} name={catalogue.name} /></div> : null}
      </div>
      {error ? <div className="mb-4"><Notice tone="bad">{error instanceof Error ? error.message : null}</Notice></div> : null}
      <ul className="space-y-4">{shown.map(({ i }) => {
        const r = rows[i]!;
        return (
          <li key={r.id ?? `new${i}`} className="grid grid-cols-2 items-end gap-3 border-b border-line pb-4 sm:grid-cols-4">
            <Field label="Metric">{(p) => <Select {...p} value={r.metric} onChange={(e) => set(i, { metric: e.target.value, is_primary: r.is_primary && !rows.some((x, k) => k !== i && x.is_primary && x.metric === e.target.value) })}>{r.metric in UNCLEAR ? <option value={r.metric}>{UNCLEAR[r.metric]}</option> : null}{catalogue.list.map((m) => <option key={m.key} value={m.key}>{m.name}</option>)}</Select>}</Field>
            <Field label="Value">{(p) => <Input {...p} required inputMode="decimal" value={r.value} onChange={(e) => set(i, { value: e.target.value })} />}</Field>
            <Field label="Spread (±)">{(p) => <Input {...p} inputMode="decimal" value={r.spread} onChange={(e) => set(i, { spread: e.target.value })} />}</Field>
            <Field label="Split">{(p) => <Input {...p} maxLength={30} value={r.split} onChange={(e) => set(i, { split: e.target.value })} />}</Field>
            <Field label="Model" className="sm:col-span-2">{(p) => <Input {...p} maxLength={200} value={r.model} onChange={(e) => set(i, { model: e.target.value })} />}</Field>
            <Field label="Dataset">{(p) => <Input {...p} maxLength={200} value={r.dataset} onChange={(e) => set(i, { dataset: e.target.value })} />}</Field>
            <span className="flex items-center justify-between gap-2 pb-1"><Checkbox label="Target" checked={r.is_primary} onChange={(e) => set(i, { is_primary: e.target.checked })} /><IconButton label="Remove this result" icon={Trash2} onClick={() => setRows(rows.filter((_, k) => k !== i))} /></span>
          </li>);
      })}</ul>
      {found.length > shown.length ? <p className="mt-4 text-mist" role="status">Showing {shown.length} of {found.length}. Search to find the others.</p> : null}
    </Dialog>
  );
}
