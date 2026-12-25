"use client";

import Link from "next/link";
import { useState } from "react";
import { Bars } from "@/components/charts";
import { Facts, Load, Meter, Notice, Num, PageHeader, Panel, Select, Status, Table, Tag } from "@/components/ui";
import type { S } from "@/lib/api";
import { bytes, compact, duration, when } from "@/lib/format";
import { useApi, useMe } from "@/lib/hooks";

type Quota = { used: number; limit: number };
type Row = { id: string; name: string; cpu_seconds: number; wall_seconds: number; storage_bytes: number; tokens: number };
type Provider = { healthy: boolean; last_error: string; configured?: boolean };

export default function Usage() {
  const me = useMe();
  const [org, setOrg] = useState("");
  const id = org || me.data?.organizations[0]?.id;
  const query = useApi<S<"UsageOut">>(id ? `/organizations/${id}/usage` : null);
  const system = useApi<S<"SystemOut">>("/system", { refetchInterval: 10_000 });
  const count = (n: number) => n.toLocaleString("en-US");
  return (
    <>
      <PageHeader title="Usage" note="Measured consumption of this month." actions={(me.data?.organizations.length ?? 0) > 1 ? <Select aria-label="Organization" className="!w-auto" value={id} onChange={(e) => setOrg(e.target.value)}>{me.data!.organizations.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</Select> : null} />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Load query={query} rows={8}>{(u) => {
          const q = u.quotas as unknown as Record<"cpu_seconds" | "llm_tokens" | "concurrent_experiments", Quota>;
          const rows = u.by_project as unknown as Row[];
          const top = Math.max(1, ...rows.map((r) => r.cpu_seconds));
          const llm = u.llm as unknown as { provider: string; model: string; requests: number; input_tokens: number; output_tokens: number; estimated_cost: number | null; currency: string }[];
          const recent = u.recent as unknown as { id: string; kind: string; at: string; cpu_seconds: number; peak_memory_mb: number; model: string; tokens: number }[];
          return (
            <div className="space-y-5">
              <Panel title="Limits" note="New experiments are refused when a limit is reached. Running ones finish."><div className="space-y-5"><Meter label="CPU time" used={q.cpu_seconds.used} limit={q.cpu_seconds.limit} format={duration} /><Meter label="Experiments at the same time" used={q.concurrent_experiments.used} limit={q.concurrent_experiments.limit} format={count} /><Meter label="Language model tokens" used={q.llm_tokens.used} limit={q.llm_tokens.limit} format={count} /></div><p className="mt-5 text-[0.8125rem] text-mist">Stored files: {bytes(u.storage_bytes)}</p></Panel>
              {rows.length ? <Panel title="Projects"><Bars title="CPU time" note="Relative to the project with the most" rows={rows.map((r) => ({ label: r.name, value: r.cpu_seconds / top, hint: duration(r.cpu_seconds) }))} format={(n) => duration(n * top)} /><div className="-mx-5 mt-4"><Table label="Usage of each project" head={["Project", { text: "CPU time", right: true }, { text: "Storage", right: true }]}>{rows.map((r) => <tr key={r.id}><td><Link className="hover:underline" href={`/app/projects/${r.id}`}>{r.name}</Link></td><Num>{duration(r.cpu_seconds)}</Num><Num>{bytes(r.storage_bytes)}</Num></tr>)}</Table></div></Panel> : null}
              {llm.length ? <Panel title="Language models" flush><Table label="Language models" head={["Model", { text: "Requests", right: true }, { text: "Tokens in", right: true }, { text: "Tokens out", right: true }, { text: "Estimated cost", right: true }]}>{llm.map((l) => <tr key={l.provider + l.model}><td>{l.model}</td><Num>{l.requests}</Num><Num>{count(l.input_tokens)}</Num><Num>{count(l.output_tokens)}</Num><Num>{l.estimated_cost === null ? "Price unknown" : `${compact(l.estimated_cost)} ${l.currency}`}</Num></tr>)}</Table></Panel> : null}
              {recent.length ? <Panel title="Latest records" flush><Table dense label="Latest records" head={["Time", "Kind", { text: "CPU time", right: true }, { text: "Memory", right: true }]}>{recent.slice(0, 12).map((r) => <tr key={r.id}><td className="text-mist">{when(r.at)}</td><td>{r.kind === "llm" ? r.model : "Run"}</td><Num>{r.cpu_seconds ? duration(r.cpu_seconds) : "—"}</Num><Num>{r.peak_memory_mb ? `${Math.round(r.peak_memory_mb)} MB` : "—"}</Num></tr>)}</Table></Panel> : null}
            </div>
          );
        }}</Load>
        <Load query={system}>{(s) => {
          const workers = s.workers as unknown as { name: string; cpus: number; memory_mb: number; sandbox_ready: boolean; sandbox_error: string; current_jobs: number }[];
          return (
            <div className="space-y-5">
              <Panel title="Workers" note={`Queue: ${Object.values(s.queue).reduce((a, b) => a + b, 0)} waiting`}>{workers.length ? <ul className="space-y-3">{workers.map((w) => <li key={w.name}><span className="flex items-center justify-between gap-3"><span className="font-mono text-xs">{w.name}</span><Status plain state={w.sandbox_ready ? "PASSED" : "FAILED"} label={w.sandbox_ready ? "Ready" : "Sandbox not ready"} /></span><span className="block text-xs text-slate">{w.cpus} cores, {w.memory_mb} MB, {w.current_jobs} running{w.sandbox_error ? `. ${w.sandbox_error}` : ""}</span></li>)}</ul> : <Notice>No execution worker is online.</Notice>}</Panel>
              <Panel title="Sources" note="Services ReplicaLab asks for papers, data and code."><ul className="space-y-2">{Object.entries(s.providers as unknown as Record<string, Provider>).map(([k, p]) => <li key={k} className="flex items-center justify-between gap-3"><span>{k}</span>{p.configured === false ? <Tag>Not configured</Tag> : <Status plain state={p.healthy ? "PASSED" : "WARNING"} label={p.healthy ? "Available" : "Failing"} />}</li>)}</ul></Panel>
              <Panel title="Installation"><Facts items={[["Version", s.version], ["Environment", s.environment], ["Isolation", s.sandbox === "docker" ? "Docker containers" : "Process (development)"], ["Language model", s.llm_configured ? "Configured" : "Off, fixed rules only"], ["Largest paper", `${s.limits.paper_mb} MB, ${s.limits.paper_pages} pages`], ["Largest dataset", `${s.limits.dataset_mb} MB`]]} /></Panel>
            </div>
          );
        }}</Load>
      </div>
    </>
  );
}
