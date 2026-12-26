"use client";

import { BookOpen, Database, FlaskConical, FolderKanban, GitBranch, Plus, Sparkle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ProjectTile } from "@/components/project-tile";
import { Button, cx, Empty, LinkButton, Load, More, Notice, PageHeader, Panel, Status } from "@/components/ui";
import { api, type S } from "@/lib/api";
import { ago, words } from "@/lib/format";
import { useApi, useMe, useSend } from "@/lib/hooks";

type Active = { id: string; project_id: string; project_name: string; number: number; name: string; state: string; runs_total: number; runs_done: number };
type Event = { id: string; project_id: string; project_name: string; summary: string; actor: string; at: string };
const order = ["REPRODUCED", "PARTIALLY_REPRODUCED", "NOT_REPRODUCED", "INCONCLUSIVE", "BLOCKED"];
const bar: Record<string, string> = { REPRODUCED: "bg-good", PARTIALLY_REPRODUCED: "bg-warn", NOT_REPRODUCED: "bg-bad", INCONCLUSIVE: "bg-idle", BLOCKED: "bg-sky" };
const tiles = [["projects", "Projects", "/app/projects", FolderKanban, "text-coral"], ["papers", "Papers read", "/app/projects", BookOpen, "text-amber"], ["datasets", "Datasets", "/app/datasets", Database, "text-teal"], ["repositories", "Repositories", "/app/repositories", GitBranch, "text-amber"], ["experiments", "Experiments", "/app/experiments", FlaskConical, "text-teal"]] as const;

export function useDemo() {
  const router = useRouter();
  return useSend(() => api<S<"ProjectOut">>("/projects/demo", { method: "POST" }), { text: "The demonstration project is ready.", then: (p) => router.push(`/app/projects/${p.id}`) });
}

export default function Dashboard() {
  const me = useMe();
  const query = useApi<S<"DashboardOut">>("/dashboard", { refetchInterval: 5_000 });
  const demo = useDemo();
  return (
    <>
      <PageHeader title={`Welcome, ${me.data?.user.name.split(" ")[0] ?? ""}`} actions={<LinkButton href="/app/projects/new" tone="primary" icon={Plus}>New project</LinkButton>} />
      <Load query={query} rows={8}>{(d) => {
        const total = Object.values(d.outcomes).reduce((a, b) => a + b, 0);
        const active = d.active_experiments as unknown as Active[];
        if (!d.counts.projects) return (
          <Panel>
            <Empty icon={FlaskConical} title="Your first reproduction" action={<><LinkButton href="/app/projects/new" tone="primary" icon={Plus}>Start with your paper</LinkButton><Button icon={Sparkle} busy={demo.isPending} onClick={() => demo.mutate()}>Open the demonstration</Button></>}>
              Bring a paper as a PDF, DOI or arXiv link. Or open the synthetic study to walk through the whole process in a few minutes.
            </Empty>
          </Panel>
        );
        return (
          <>
          <ul className="mb-4 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">{tiles.map(([key, label, href, Icon, tone]) => (
            <li key={key} className="max-sm:last:col-span-2"><Link href={href} className="panel lift flex items-center justify-between gap-3 px-4 py-3.5"><span><span className="block text-[0.8125rem] text-mist">{label}</span><span className="tnum block text-2xl leading-tight font-semibold">{d.counts[key] ?? 0}</span></span><Icon size={26} strokeWidth={1.5} aria-hidden className={cx("shrink-0", tone)} /></Link></li>))}</ul>
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
            <div className="space-y-4">
              {d.workers.length === 0 ? <Notice title="No worker is online">Papers and experiments wait in the queue until a worker starts. Run <code className="font-mono">make worker</code> in the project folder.</Notice> : null}
              <Panel title="Projects" action={<More href="/app/projects">All projects</More>} flush>
                <ul>{d.projects.map((p) => (
                  <li key={p.id} className="border-t border-line">
                    <Link href={`/app/projects/${p.id}`} className="grid gap-x-4 gap-y-1 px-5 py-3 transition-colors hover:bg-raised/60 sm:grid-cols-[auto_minmax(0,1fr)_auto] sm:items-center">
                      <span className="max-sm:hidden"><ProjectTile small about={`${p.domain} ${p.name} ${p.paper_title}`} /></span>
                      <span className="min-w-0"><span className="block truncate font-medium">{p.name}</span><span className="block truncate text-[0.8125rem] text-slate">{p.paper_title || "No paper yet"}</span></span>
                      <span className="flex flex-wrap items-center gap-x-4 gap-y-1 sm:justify-end"><span className="text-[0.8125rem] text-mist">{p.next_step}</span>{p.outcome ? <Status state={p.outcome} /> : null}</span>
                    </Link>
                  </li>))}</ul>
              </Panel>
              <Panel title="In progress" flush>
                {active.length ? <ul>{active.map((e) => (
                  <li key={e.id} className="border-t border-line">
                    <Link href={`/app/projects/${e.project_id}/experiments/${e.id}`} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 py-3.5 hover:bg-raised/60">
                      <span className="min-w-0"><span className="block font-medium">#{e.number} {e.name}</span><span className="block text-[0.8125rem] text-slate">{e.project_name}</span></span>
                      <span className="flex items-center gap-4"><span className="tnum text-[0.8125rem] text-mist">{e.runs_done} of {e.runs_total} runs</span><Status state={e.state} /></span>
                    </Link>
                  </li>))}</ul> : <p className="px-5 pb-5 text-mist">Nothing is running or waiting for approval.</p>}
              </Panel>
              <Panel title="Recent activity">
                <ol className="divide-y divide-line">{(d.activity as unknown as Event[]).slice(0, 8).map((e) => (
                  <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2 text-[0.8125rem] first:pt-0"><Link href={`/app/projects/${e.project_id}/audit`} className="hover:underline">{e.summary}</Link><span className="text-xs text-slate">{e.project_name}, {ago(e.at)}</span></li>))}</ol>
              </Panel>
            </div>
            <div className="space-y-4">
              <Panel title="Outcomes" note={total ? `Latest decision of ${total} experiment${total === 1 ? "" : "s"}` : undefined}>
                {total ? (
                  <>
                    <div aria-hidden className="flex h-3 gap-0.5 overflow-hidden rounded-full">{order.filter((o) => d.outcomes[o]).map((o) => <span key={o} className={bar[o]} style={{ flex: d.outcomes[o] }} />)}</div>
                    <ul className="mt-3">{order.map((o) => <li key={o} className="flex items-center justify-between py-1.5">{d.outcomes[o] ? <Status state={o} plain /> : <span className="text-xs text-slate">{words(o)}</span>}<span className="tnum font-mono">{d.outcomes[o] ?? 0}</span></li>)}</ul>
                  </>
                ) : <p className="text-mist">Decisions appear after the first completed experiment.</p>}
              </Panel>
              <Panel title="Workers">{d.workers.length ? <ul className="space-y-2.5">{(d.workers as unknown as { name: string; cpus: number; memory_mb: number; sandbox_ready: boolean }[]).map((w) => <li key={w.name} className="flex items-center justify-between gap-3"><span className="min-w-0"><span className="block truncate font-mono text-xs">{w.name}</span><span className="block text-xs text-slate">{w.cpus} cores, {Math.round(w.memory_mb / 1024)} GB</span></span><Status plain state={w.sandbox_ready ? "PASSED" : "FAILED"} label={w.sandbox_ready ? "Ready" : "Not ready"} /></li>)}</ul> : <p className="text-mist">None is online.</p>}</Panel>
            </div>
          </div>
          </>
        );
      }}</Load>
    </>
  );
}
