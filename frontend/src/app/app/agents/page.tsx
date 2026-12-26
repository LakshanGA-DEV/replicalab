"use client";

import Link from "next/link";
import { useState } from "react";
import { Button, Code, Dialog, Facts, Load, Num, PageHeader, Panel, Select, Status, Table, Tag } from "@/components/ui";
import type { S } from "@/lib/api";
import { ago, duration, words } from "@/lib/format";
import { useApi, type Page } from "@/lib/hooks";

type Agent = { key: string; name: string; responsibility: string; version: string; tools: string[]; failure_conditions: string[]; max_attempts: number; budget_seconds: number };

export default function Agents() {
  const [agent, setAgent] = useState("");
  const [limit, setLimit] = useState(25);
  const [open, setOpen] = useState<S<"AgentRunOut"> | null>(null);
  const team = useApi<Agent[]>("/agents", { staleTime: Infinity });
  const runs = useApi<Page<S<"AgentRunOut">>>(`/agents/runs?limit=${limit}&agent=${agent}`, { placeholderData: (old) => old });
  const name = (key: string) => team.data?.find((a) => a.key === key)?.name ?? words(key);
  return (
    <>
      <PageHeader title="Agents" note="Each agent has one task, a fixed set of tools and a time limit. None of them can approve an experiment or decide an outcome." />
      <Load query={team} rows={8}>{(all) => (
        <ul className="mb-6 grid gap-4 md:grid-cols-2">{all.map((a) => (
          <li key={a.key} className="panel p-5">
            <h2 className="flex items-baseline justify-between gap-3 text-base font-semibold">{a.name}<span className="font-mono text-xs font-normal text-slate">{a.version}</span></h2>
            <p className="mt-1 text-mist">{a.responsibility}</p>
            <p className="mt-3 flex flex-wrap gap-1.5">{a.tools.map((t) => <Tag key={t} tone="teal">{t}</Tag>)}</p>
            <details className="mt-3 text-[0.8125rem] text-mist"><summary className="text-slate hover:text-ink">Limits</summary><ul className="mt-1.5 list-disc space-y-1 pl-4"><li>At most {a.max_attempts} {a.max_attempts === 1 ? "attempt" : "attempts"} and {duration(a.budget_seconds)}.</li>{a.failure_conditions.map((f) => <li key={f}>Stops when: {f.charAt(0).toLowerCase() + f.slice(1)}</li>)}</ul></details>
          </li>))}</ul>
      )}</Load>
      <Load query={runs}>{(page) => (
        <Panel title="Recorded runs" note={`${page.total} in your projects`} flush action={<Select aria-label="Agent" className="!h-8 !w-auto" value={agent} onChange={(e) => setAgent(e.target.value)}><option value="">Every agent</option>{team.data?.map((a) => <option key={a.key} value={a.key}>{a.name}</option>)}</Select>}>
          <Table label="Agent runs" head={["Agent", "State", "Mode", { text: "Time", right: true }, "Started", ""]}>{page.items.map((r) => <tr key={r.id}><td className="font-medium">{name(r.agent)}</td><td><Status plain state={r.state} />{r.error ? <span className="block max-w-sm text-xs text-mist">{r.error}</span> : null}</td><td className="text-mist">{r.mode === "deterministic" ? "Fixed rules" : words(r.mode)}</td><Num>{duration(r.duration_ms / 1000)}</Num><td className="whitespace-nowrap text-mist">{ago(r.created_at)}</td><td className="text-right"><button type="button" className="link font-medium" onClick={() => setOpen(r)}>Details</button></td></tr>)}</Table>
          {page.total > page.items.length && limit < 200 ? <div className="border-t border-line p-4 text-center"><Button small busy={runs.isFetching} onClick={() => setLimit(Math.min(200, limit + 50))}>Show more</Button></div> : null}
        </Panel>
      )}</Load>
      <Dialog side open={open !== null} onClose={() => setOpen(null)} title={open ? name(open.agent) : ""}>
        {open ? <div className="space-y-4"><Facts items={[["State", <Status key="s" plain state={open.state} />], ["Version", open.agent_version], ["Attempts", open.attempts], ["Time", duration(open.duration_ms / 1000)], ["Trace", <span key="t" className="font-mono text-xs break-all">{open.trace_id || "—"}</span>], ["Project", <Link key="p" className="link" href={`/app/projects/${open.project_id}`}>Open</Link>]]} /><h3 className="text-sm font-semibold">Input</h3><Code label="Input">{JSON.stringify(open.input, null, 2)}</Code><h3 className="text-sm font-semibold">Output</h3><Code tall label="Output">{JSON.stringify(open.output, null, 2)}</Code></div> : null}
      </Dialog>
    </>
  );
}
