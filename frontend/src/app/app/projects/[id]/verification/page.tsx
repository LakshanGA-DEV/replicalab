"use client";

import { Check, CircleDashed, Download, FileText, RotateCw } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { MetricComparison, type Comparison } from "@/components/charts";
import { Comments, EvidenceQuote, Split } from "@/components/project-parts";
import { ProtocolDialog, ProtocolFacts } from "@/components/protocol";
import { Button, cx, Digest, Empty, Facts, LinkButton, Load, Notice, PageHeader, Panel, Select, Status, Tag } from "@/components/ui";
import { api, type S } from "@/lib/api";
import { compact, difference, metric, percent, pValue, when, words } from "@/lib/format";
import { useApi, useProject, useSend } from "@/lib/hooks";

type V = S<"VerificationOut">;
const categories = [["metric", "Results"], ["methodology", "Method"], ["execution", "Execution"], ["data", "Data"], ["integrity", "Integrity"]] as const;

function Statistics({ c }: { c: Comparison }) {
  const s = c.summary;
  if (!s) return <p className="text-mist">{c.reason}</p>;
  return (
    <div className="grid gap-x-10 gap-y-4 md:grid-cols-2">
      <div>
        <Facts items={[
          ["Published", <span key="p" className="text-orange">{metric(c.published, c.is_fraction)}{c.published_spread !== null ? ` ± ${c.is_fraction ? (c.published_spread * 100).toFixed(2) : compact(c.published_spread)} (${c.published_spread_kind || "spread"})` : ""}</span>],
          ...(c.published_model || c.published_dataset ? [["Reported for", [c.published_model, c.published_dataset].filter(Boolean).join(", ")] as [string, string]] : []),
          ["Reproduced mean", <span key="r" className="text-blue">{metric(s.mean, c.is_fraction)}</span>],
          ["Standard deviation", s.std === null ? "—" : c.is_fraction ? `${(s.std * 100).toFixed(2)} pp` : compact(s.std)],
          [`${percent(s.confidence, 0)} confidence interval`, s.ci ? `${metric(s.ci[0], c.is_fraction)} to ${metric(s.ci[1], c.is_fraction)}` : "Needs two runs"],
          ["Absolute difference", difference(c.difference, c.is_fraction)], ["Relative difference", c.relative_difference_percent === null ? "—" : `${c.relative_difference_percent.toFixed(2)}%`],
        ]} />
      </div>
      <div>
        <Facts items={[
          ["Difference from the published value", c.difference_test?.ok ? `p = ${pValue(c.difference_test.p_value)}` : "Not testable"],
          ...(c.difference_test?.p_adjusted !== undefined && c.difference_test?.p_adjusted !== null ? [["Adjusted", `p = ${pValue(c.difference_test.p_adjusted)} (${words(c.difference_test.correction ?? "")})`] as [string, string]] : []),
          ["Equivalent within the tolerance", c.equivalence?.ok ? `${c.equivalence.equivalent ? "Yes" : "Not shown"}, p = ${pValue(c.equivalence.p_value)}` : "Not testable"],
          ...(c.non_inferiority?.ok ? [["Not worse than published", `${c.non_inferiority.non_inferior ? "Yes" : "Not shown"}, p = ${pValue(c.non_inferiority.p_value)}`] as [string, string]] : []),
          ["Standardized difference", c.effect_size === null ? "—" : compact(c.effect_size)],
          ["Power for the tolerance", c.sensitivity?.ok ? `${percent(c.sensitivity.power, 0)}${c.sensitivity.runs_for_80_percent ? `, 80% needs ${c.sensitivity.runs_for_80_percent} runs` : ""}` : "—"],
        ]} />
        {c.difference_test?.ok ? <p className="mt-3 text-xs text-slate">Assumptions: {c.difference_test.assumptions.join(" ")} A large p value does not prove that two results are the same.</p> : null}
      </div>
      {c.published_evidence?.quote ? <div className="md:col-span-2"><EvidenceQuote evidence={c.published_evidence} /></div> : null}
    </div>
  );
}

function Detail({ v, project, protocol }: { v: V; project: string; protocol?: S<"ProtocolOut"> }) {
  const rows = v.comparisons as unknown as Comparison[];
  const [open, setOpen] = useState(rows[0]?.metric ?? "");
  const chosen = rows.find((r) => r.metric === open);
  const lineage = v.lineage as unknown as { step: string; present: boolean; detail: string; digest: string; optional: boolean }[];
  const findings = v.audit_findings as { level: string; title: string; detail: string }[];
  return (
    <Split aside={
      <>
        <Panel title="Independent check" action={<Status plain state={v.audit_verdict || "PENDING"} />} note="Recalculated from the stored files with a second implementation. It can object to the decision, not change it.">
          <ul className="space-y-3">{findings.map((f, i) => <li key={i}><span className={cx("font-medium", f.level === "problem" && "text-bad")}>{f.title}</span><span className="block text-mist">{f.detail}</span></li>)}</ul>
        </Panel>
        <Panel title="Where it all comes from">
          <ol>{lineage.map((l, i) => (
            <li key={`${l.step}${i}`} className="relative flex gap-3 pb-3.5 last:pb-0">
              {i < lineage.length - 1 ? <span aria-hidden className="absolute top-5 bottom-0 left-[8.5px] w-px bg-line-strong" /> : null}
              {l.present ? <Check size={18} aria-label="Available" className="mt-0.5 shrink-0 text-good" /> : <CircleDashed size={18} aria-label={l.optional ? "Not used" : "Missing"} className={cx("mt-0.5 shrink-0", l.optional ? "text-slate" : "text-bad")} />}
              <span className="min-w-0"><span className="block font-medium">{l.step}</span><span className="block text-xs break-words text-mist">{l.detail || (l.optional ? "Not used" : "Missing")}</span>{l.digest ? <Digest value={l.digest} length={14} /> : null}</span>
            </li>))}</ol>
        </Panel>
        <Panel title="Record"><Facts items={[["Decided", when(v.created_at)], ["Checked", when(v.audited_at)], ["Rules", `Engine ${v.engine_version}`], ["Criteria", <Digest key="d" value={v.protocol_digest} />]]} /></Panel>
        <Comments project={project} type="verification" subject={v.id} />
      </>
    }>
      <section className={cx("panel p-6", v.outcome === "REPRODUCED" ? "border-good/40" : v.outcome === "NOT_REPRODUCED" ? "border-bad/40" : v.outcome === "PARTIALLY_REPRODUCED" ? "border-warn/40" : "")} aria-label="Decision">
        <div className="flex flex-wrap items-center gap-3"><Status state={v.outcome} /><Link className="link text-[0.8125rem]" href={`/app/projects/${project}/experiments/${v.experiment_id}`}>Experiment #{v.experiment_number}</Link></div>
        <p className="mt-3 max-w-[70ch] font-display text-lg leading-snug">{v.rationale}</p>
      </section>
      {rows.length ? <MetricComparison rows={rows} detail /> : null}
      {chosen ? <Panel title="Statistics" action={<Select aria-label="Metric" className="!h-8 !w-auto" value={open} onChange={(e) => setOpen(e.target.value)}>{rows.map((r) => <option key={r.metric} value={r.metric}>{r.label}</option>)}</Select>}><Statistics c={chosen} /></Panel> : null}
      <Panel title="Every check" note="A critical check that fails or cannot be evaluated blocks a positive decision." flush>
        {categories.map(([key, title]) => {
          const list = v.criteria.filter((c) => c.category === key);
          return list.length ? (
            <div key={key}>
              <h3 className="border-t border-line bg-raised/50 px-5 py-2 text-[0.8125rem] font-semibold">{title}</h3>
              <ul>{list.map((c) => (
                <li key={c.key} className="grid gap-x-4 gap-y-1 border-t border-line px-5 py-3 sm:grid-cols-[8.5rem_minmax(0,1fr)_auto] sm:items-start">
                  <Status plain state={c.state} />
                  <span className="min-w-0"><span className="font-medium">{c.label}</span><span className="block text-mist">{c.explanation}</span>
                    {c.state !== "PASSED" && (c.expected || c.observed) ? <span className="mt-1 block text-xs break-words"><span className="text-orange">Paper: {c.expected || "not stated"}</span><br /><span className="text-blue">Experiment: {c.observed || "not available"}</span></span> : null}</span>
                  <span><Tag>{words(c.level)}</Tag></span>
                </li>))}</ul>
            </div>
          ) : null;
        })}
      </Panel>
      {v.limitations.length ? <Panel title="Limitations"><ul className="list-disc space-y-1.5 pl-5 text-mist">{(v.limitations as string[]).map((l) => <li key={l}>{l}</li>)}</ul></Panel> : null}
      {protocol ? <Panel title={`Criteria, version ${protocol.version}`} note={`Locked ${when(protocol.locked_at)}`}><ProtocolFacts p={protocol} project={project} /></Panel> : null}
    </Split>
  );
}

function Page() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const wanted = useSearchParams().get("id");
  const { can } = useProject(id);
  const [writing, setWriting] = useState(false);
  const query = useApi<V[]>(`/projects/${id}/verifications`, { refetchInterval: 8000 });
  const protocols = useApi<S<"ProtocolOut">[]>(`/projects/${id}/protocols`);
  const again = useSend((e: string) => api<V>(`/projects/${id}/experiments/${e}/verify`, { method: "POST" }), { text: "Verified again from the stored files.", then: (v) => router.replace(`/app/projects/${id}/verification?id=${v.id}`) });
  const report = useSend((v: string) => api(`/projects/${id}/reports`, { json: { verification_id: v } }), { text: "Report created.", then: () => router.push(`/app/projects/${id}/reports`) });
  return (
    <Load query={query} rows={10}>{(all) => {
      const v = all.find((x) => x.id === wanted) ?? all[0];
      if (!v) return (
        <>
          <PageHeader title="Verification" note="The comparison of the experiment with the published results." actions={can("edit") ? <Button onClick={() => setWriting(true)}>Set the criteria</Button> : null} />
          {protocols.data?.length ? <div className="space-y-5">{protocols.data.map((p) => <Panel key={p.id} title={`Criteria, version ${p.version}`} note={p.locked_at ? `Locked ${when(p.locked_at)}` : "Draft"}><ProtocolFacts p={p} project={id} /></Panel>)}</div> : <div className="panel"><Empty title="No decision yet" action={<LinkButton href={`/app/projects/${id}/experiments`}>Go to the experiments</LinkButton>}>It is made automatically when an experiment finishes.</Empty></div>}
          {writing ? <ProtocolDialog project={id} parent={protocols.data?.[0] ?? null} close={() => setWriting(false)} done={() => setWriting(false)} /> : null}
        </>
      );
      return (
        <>
          <PageHeader title="Verification" actions={<>
            {all.length > 1 ? <Select aria-label="Decision" className="!w-auto max-w-72" value={v.id} onChange={(e) => router.replace(`/app/projects/${id}/verification?id=${e.target.value}`)}>{all.map((x) => <option key={x.id} value={x.id}>Experiment #{x.experiment_number}, {when(x.created_at)}</option>)}</Select> : null}
            <a className="inline-flex h-10 items-center gap-2 rounded-md border border-line-strong bg-raised px-4 font-medium hover:border-violet" href={`/api/v1/projects/${id}/verifications/${v.id}/manifest`} download={`manifest-${v.id}.json`}><Download size={16} aria-hidden />Manifest</a>
            {can("edit") ? <><Button icon={RotateCw} busy={again.isPending} onClick={() => again.mutate(v.experiment_id)}>Verify again</Button><Button tone="primary" icon={FileText} busy={report.isPending} onClick={() => report.mutate(v.id)}>Create a report</Button></> : null}
          </>} />
          {v.audit_verdict === "CHALLENGED" ? <div className="mb-5"><Notice tone="bad" title="The independent check disagrees">Do not rely on this decision before the objection is resolved.</Notice></div> : null}
          <Detail key={v.id} v={v} project={id} protocol={protocols.data?.find((p) => p.id === v.protocol_id)} />
        </>
      );
    }}</Load>
  );
}
export default function VerificationPage() {
  return <Suspense><Page /></Suspense>;
}
