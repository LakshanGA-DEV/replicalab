"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { RunSpread } from "@/components/charts";
import { cx, Empty, LinkButton, Load, Notice, Num, PageHeader, Panel, Select, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { difference, metric, networkName, pValue, settingName, value } from "@/lib/format";

type Test = { ok: boolean; note?: string; test: string; p_value: number | null; mean_difference: number; assumptions: string[] } | null;
type Comparison = {
  experiments: { id: string; number: number; name: string }[]; baseline: string; notes: string[];
  metrics: { metric: string; label: string; direction: string; is_fraction: boolean; experiments: { id: string; summary: { n: number; mean: number; std: number | null; ci: [number, number] | null }; values: Record<string, number>; test: Test }[] }[];
  differences: { path: string; values: Record<string, unknown> }[];
};

function Page() {
  const { id } = useParams<{ id: string }>();
  const ids = useSearchParams().get("ids")?.split(",").filter(Boolean) ?? [];
  const [open, setOpen] = useState("");
  const query = useQuery({ queryKey: ["compare", id, ...ids], enabled: ids.length > 1, retry: false, queryFn: () => api<Comparison>(`/projects/${id}/experiments/compare`, { json: { experiment_ids: ids } }) });
  if (ids.length < 2) return <Empty title="Choose at least two experiments" action={<LinkButton href={`/app/projects/${id}/experiments`}>Back to the list</LinkButton>} />;
  return (
    <>
      <PageHeader title="Compare experiments" note="The first one is the baseline. Differences are tested only when both use the same data." actions={<LinkButton href={`/app/projects/${id}/experiments`}>Back to the list</LinkButton>} />
      <Load query={query} rows={8}>{(c) => {
        const m = c.metrics.find((x) => x.metric === open) ?? c.metrics[0];
        const number = (e: string) => c.experiments.find((x) => x.id === e)?.number;
        const tested = m?.experiments.find((e) => e.test?.ok)?.test;
        return (
          <div className="space-y-5">
            {c.notes.map((n) => <Notice key={n} tone="idle">{n}</Notice>)}
            <Panel title="What differs" flush>
              {c.differences.length ? <Table label="Differences in the configuration" head={["Setting", ...c.experiments.map((e) => <Link key={e.id} className="hover:underline" href={`/app/projects/${id}/experiments/${e.id}`}>#{e.number} {e.name}</Link>)]}>{c.differences.map((d) => <tr key={d.path}><td title={d.path}>{settingName(d.path)}</td>{c.experiments.map((e) => <td key={e.id} className="break-words">{d.path.endsWith("architecture") ? networkName(String(d.values[e.id])) : value(d.values[e.id])}</td>)}</tr>)}</Table> : <p className="px-5 pb-5 text-mist">The configurations are identical.</p>}
            </Panel>
            {m ? (
              <Panel title="Results" action={<Select aria-label="Metric" className="!h-8 !w-auto" value={m.metric} onChange={(e) => setOpen(e.target.value)}>{c.metrics.map((x) => <option key={x.metric} value={x.metric}>{x.label}</option>)}</Select>}>
                <RunSpread title={m.label} isFraction={m.is_fraction} groups={m.experiments.map((e) => ({ name: `#${number(e.id)}`, mean: e.summary.mean, values: Object.entries(e.values).map(([seed, v]) => ({ seed, value: v })) }))} />
                <div className="-mx-5 mt-4"><Table label={`Results for ${m.label}`} head={["Experiment", { text: "Runs", right: true }, { text: "Mean", right: true }, { text: "95% interval", right: true }, { text: "Difference", right: true }, { text: "p value", right: true }, "Test"]}>
                  {m.experiments.map((e) => <tr key={e.id}><td className="font-medium">#{number(e.id)}{e.id === c.baseline ? <span className="ml-1.5 text-xs text-slate">baseline</span> : null}</td><Num>{e.summary.n}</Num><Num>{metric(e.summary.mean, m.is_fraction)}</Num><Num>{e.summary.ci ? `${metric(e.summary.ci[0], m.is_fraction)} – ${metric(e.summary.ci[1], m.is_fraction)}` : "—"}</Num><Num>{e.test?.ok ? difference(e.test.mean_difference, m.is_fraction) : "—"}</Num><Num>{e.test?.ok ? pValue(e.test.p_value) : "—"}</Num><td className={cx("text-mist", "min-w-32")}>{e.test?.ok ? e.test.test : (e.test?.note ?? "—")}</td></tr>)}
                </Table></div>
                {tested ? <p className="mt-3 text-xs text-slate">Assumptions: {tested.assumptions.join(" ")}</p> : null}
              </Panel>
            ) : <Notice>These experiments share no metric.</Notice>}
          </div>
        );
      }}</Load>
    </>
  );
}
export default function ComparePage() {
  return <Suspense><Page /></Suspense>;
}
