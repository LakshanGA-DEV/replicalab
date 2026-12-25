"use client";

import { FileText, RotateCw } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { EvidenceQuote, FileDrop, Split } from "@/components/project-parts";
import { Button, Digest, Empty, Facts, Field, Input, isRunning, LinkButton, Load, Notice, PageHeader, Panel, Status, Table, Tag } from "@/components/ui";
import { api, type S } from "@/lib/api";
import { ago, bytes, words } from "@/lib/format";
import { useApi, useProject, useSend } from "@/lib/hooks";

function AddPaper({ id }: { id: string }) {
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [reference, setReference] = useState("");
  const upload = useSend(() => { const form = new FormData(); form.set("file", file!); return api(`/projects/${id}/papers/upload`, { form }); }, { text: "The paper is being read.", then: () => setFile(null) });
  const add = useSend(() => api(`/projects/${id}/papers/reference`, { json: { reference } }), { text: "The paper is being fetched.", then: () => setReference("") });
  const blank = useSend(() => api(`/projects/${id}/methodologies`, { method: "POST" }), { then: () => router.push(`/app/projects/${id}/methodology`) });
  return (
    <Panel title="Add a paper" note="The text is read as data. Instructions inside a paper are never followed.">
      <div className="grid gap-6 md:grid-cols-2">
        <div className="space-y-3">
          <FileDrop label="Paper as PDF" accept="application/pdf,.pdf" hint="PDF with selectable text, up to 25 MB" file={file} onFile={setFile} />
          <Button tone="primary" className="w-full" disabled={!file} busy={upload.isPending} onClick={() => upload.mutate()}>Read this PDF</Button>
        </div>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <Field label="DOI, arXiv link or title" hint="Open-access PDFs are downloaded when the publisher allows it. Otherwise you get the bibliographic record and can upload the PDF.">
            {(p) => <Input {...p} required minLength={3} value={reference} onChange={(e) => setReference(e.target.value)} placeholder="10.1145/2939672.2939785 or arxiv.org/abs/1603.02754" />}
          </Field>
          <Button type="submit" className="w-full" busy={add.isPending}>Look it up</Button>
          <p className="border-t border-line pt-3 text-mist">No PDF at hand? <button type="button" className="link font-medium" onClick={() => blank.mutate()}>Enter the methodology by hand</button></p>
        </form>
      </div>
    </Panel>
  );
}

function Reader({ project, paper }: { project: string; paper: S<"PaperOut"> }) {
  const query = useApi<S<"PaperDetail">>(`/projects/${project}/papers/${paper.id}`);
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Load query={query} rows={8}>{(p) => {
      const section = p.sections.find((s) => s.id === open) ?? p.sections[0];
      return (
        <>
          {p.abstract ? <Panel title="Abstract"><p className="max-w-[75ch] text-mist">{p.abstract}</p></Panel> : null}
          {p.claims.length ? (
            <Panel title="Claims" note="Statements the paper makes about its results. ReplicaLab tests the numbers, not the wording.">
              <ul className="space-y-3">{p.claims.map((c) => <li key={c.id}><div className="mb-1"><Tag>{words(c.kind)}</Tag></div>{c.evidence ? <EvidenceQuote evidence={c.evidence} /> : <p>{c.text}</p>}</li>)}</ul>
            </Panel>
          ) : null}
          {section ? (
            <Panel title="Text as it was read" note="Compare it with the PDF when a value looks wrong. Every quote refers to this text." flush>
              <div className="grid border-t border-line md:grid-cols-[15rem_minmax(0,1fr)]">
                <ul className="max-h-[30rem] overflow-y-auto border-b border-line py-2 md:border-r md:border-b-0" aria-label="Sections">
                  {p.sections.map((s) => <li key={s.id}><button type="button" aria-pressed={s.id === section.id} onClick={() => setOpen(s.id)} className="block w-full px-4 py-1.5 text-left text-[0.8125rem] text-mist hover:text-ink aria-pressed:bg-raised aria-pressed:text-ink"><span className="line-clamp-2">{s.title || words(s.kind)}</span><span className="text-xs text-slate">Page {s.page_start}{s.kind !== "text" ? `, ${s.kind}` : ""}</span></button></li>)}
                </ul>
                <div className="max-h-[30rem] overflow-y-auto p-5" tabIndex={0} role="region" aria-label="Section text">
                  <h3 className="mb-2 text-base font-semibold">{section.title}</h3>
                  {section.rows.length ? <Table dense label={section.title} head={(section.rows[0] as string[]).map(String)}>{(section.rows.slice(1) as string[][]).map((r, i) => <tr key={i}>{r.map((c, k) => <td key={k}>{c}</td>)}</tr>)}</Table> : <p className="max-w-[72ch] leading-relaxed break-words whitespace-pre-wrap text-mist">{section.text}</p>}
                </div>
              </div>
            </Panel>
          ) : null}
        </>
      );
    }}</Load>
  );
}

export default function PaperPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useProject(id);
  const [adding, setAdding] = useState(false);
  const [chosen, setChosen] = useState("");
  const query = useApi<S<"PaperOut">[]>(`/projects/${id}/papers`, { refetchInterval: (q) => (q.state.data?.some((p) => isRunning(p.state) || p.state === "CREATED") ? 1500 : false) });
  const retry = useSend((paper: string) => api(`/projects/${id}/papers/${paper}/retry`, { method: "POST" }));
  return (
    <Load query={query} rows={8}>{(papers) => {
      const p = papers.find((x) => x.id === chosen) ?? papers[0];
      if (!p) return can("edit") ? <><PageHeader title="Paper" note="Start with the publication you want to reproduce." /><AddPaper id={id} /></> : <Empty icon={FileText} title="No paper yet">A researcher has to add one.</Empty>;
      const busy = isRunning(p.state) || p.state === "CREATED";
      return (
        <>
          <PageHeader title={p.title || "Reading the paper"} note={(p.authors as string[]).join(", ")} actions={can("edit") ? <Button onClick={() => setAdding(!adding)}>{adding ? "Close" : "Add another paper"}</Button> : null} />
          <div className="space-y-5">
            {adding ? <AddPaper id={id} /> : null}
            {busy ? <Notice tone="live" title="Reading the paper">Text, tables and values are extracted in a separate process. This usually takes a few seconds.</Notice> : null}
            {p.state === "FAILED" ? <Notice tone="bad" title="The paper could not be read" action={can("edit") ? <Button small icon={RotateCw} busy={retry.isPending} onClick={() => retry.mutate(p.id)}>Try again</Button> : null}>{p.error}</Notice> : null}
            {p.state === "REVIEW_REQUIRED" ? <Notice tone="ask" title="Check what was found" action={<LinkButton small tone="primary" href={`/app/projects/${id}/methodology`}>Review the methodology</LinkButton>}>Values are taken over only after you approve them.</Notice> : null}
            {(p.warnings as string[]).map((w) => <Notice key={w}>{w}</Notice>)}
            <Split aside={
              <>
                <Panel title="Record">
                  <Facts items={[
                    ["State", <Status key="s" plain state={p.state} />], ["Source", words(p.source_type)], ["Venue", p.venue || "—"], ["Year", p.year ?? "—"],
                    ["DOI", p.doi ? <a key="d" className="link break-all" href={`https://doi.org/${p.doi}`} target="_blank" rel="noreferrer">{p.doi}</a> : "—"],
                    ["arXiv", p.arxiv_id ? <a key="a" className="link" href={`https://arxiv.org/abs/${p.arxiv_id}`} target="_blank" rel="noreferrer">{p.arxiv_id}</a> : "—"],
                    ["License", p.license || "Not stated"], ["Pages", p.page_count || "—"], ["File", p.file_size ? bytes(p.file_size) : "—"], ["SHA-256", <Digest key="h" value={p.file_digest} />], ["Read with", p.extractor_version || "—"],
                  ]} />
                </Panel>
                {papers.length > 1 ? <Panel title="All papers"><ul className="space-y-2">{papers.map((x) => <li key={x.id}><button type="button" aria-pressed={x.id === p.id} className="w-full text-left hover:underline aria-pressed:font-semibold" onClick={() => setChosen(x.id)}>{x.title || x.source_ref}<span className="block text-xs font-normal text-slate">{ago(x.created_at)}</span></button></li>)}</ul></Panel> : null}
              </>
            }>{busy ? null : <Reader project={id} paper={p} />}</Split>
          </div>
        </>
      );
    }}</Load>
  );
}
