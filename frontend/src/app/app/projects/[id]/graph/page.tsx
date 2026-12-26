"use client";

import { Background, Controls, Handle, Panel as Overlay, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { Beaker, BookOpen, Boxes, Columns3, Database, Dumbbell, FileCheck2, FlaskConical, GitBranch, HardDrive, MessageSquareQuote, Ruler, Scissors, Settings2, Target, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState, type ReactNode } from "react";
import { spokes, Wheel, type Decision } from "@/components/board";
import { cx, Empty, Facts, Input, Load, PageHeader, Panel, Select, Status, Table } from "@/components/ui";
import type { S } from "@/lib/api";
import type { Board } from "@/lib/board";
import { words } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type G = { id: string; kind: string; label: string; detail: string; state: string; facts: { label: string; value: string; page?: number }[]; link: string };
type E = { id: string; source: string; target: string; relation: string; state: string };

const icons: Record<string, LucideIcon> = { paper: BookOpen, claim: MessageSquareQuote, methodology: Beaker, dataset: Database, features: Columns3, split: Scissors, training: Dumbbell, model: Boxes, file: HardDrive, repository: GitBranch, execution: FlaskConical, metric: Ruler, published: Target, reproduced: FileCheck2 };
const teal = new Set(["dataset", "model", "file", "repository", "execution", "metric", "reproduced"]);
const amber = new Set(["methodology", "features", "preprocessing", "hyperparameters", "split", "training"]);
const tone = (kind: string) => (teal.has(kind) ? "text-teal border-teal/70" : amber.has(kind) ? "text-amber border-amber/70" : "text-coral border-coral/70");

function Card({ data, selected }: NodeProps<Node<{ item: G; flagged: boolean }>>) {
  const { item, flagged } = data;
  const Icon = icons[item.kind] ?? Settings2;
  return (
    <div className={cx("w-56 rounded-[1.6rem] border-[1.5px] bg-surface px-4 py-2.5 text-left", selected ? "selected" : flagged ? "border-bad" : item.state === "MISSING" ? "border-dashed border-line-strong" : tone(item.kind).split(" ")[1])}>
      <Handle type="target" position={Position.Top} className="!border-0 !bg-transparent" />
      <span className={cx("flex items-center gap-1.5 text-2xs", tone(item.kind).split(" ")[0])}><Icon size={12} aria-hidden />{words(item.kind)}</span>
      <span className="mt-0.5 line-clamp-2 text-xs leading-snug font-medium text-ink">{item.label}</span>
      {flagged ? <span className="mt-1 block text-2xs font-medium text-bad">Contradiction</span> : item.state === "MISSING" ? <span className="mt-1 block text-2xs text-slate">Not described</span> : null}
      <Handle type="source" position={Position.Bottom} className="!border-0 !bg-transparent" />
    </div>
  );
}
const nodeTypes = { card: Card };

/** Rows by distance from the paper, in the order the server sends. */
function place(nodes: G[], edges: E[], flagged: Set<string>): Node<{ item: G; flagged: boolean }>[] {
  const depth = new Map<string, number>(nodes.map((n) => [n.id, 0]));
  for (let pass = 0; pass < nodes.length; pass += 1) {
    let moved = false;
    for (const e of edges) {
      const next = (depth.get(e.source) ?? 0) + 1;
      if (depth.has(e.target) && next > depth.get(e.target)! && next < nodes.length) { depth.set(e.target, next); moved = true; }
    }
    if (!moved) break;
  }
  const rows = new Map<number, G[]>();
  for (const n of nodes) rows.set(depth.get(n.id)!, [...(rows.get(depth.get(n.id)!) ?? []), n]);
  const widest = Math.max(1, ...[...rows.values()].map((c) => c.length));
  return [...rows].flatMap(([d, list]) => list.map((item, i) => ({ id: item.id, type: "card", position: { x: (i + (widest - list.length) / 2) * 244, y: d * 118 }, data: { item, flagged: flagged.has(item.id) } })));
}

function Graph({ g, wheel }: { g: S<"GraphOut">; wheel: ReactNode }) {
  const nodes = g.nodes as unknown as G[];
  const edges = g.edges as unknown as E[];
  const issues = g.issues as unknown as { node: string; kind: string; text: string }[];
  const [open, setOpen] = useState<string>(issues.find((i) => i.kind === "contradiction")?.node ?? nodes[0]?.id ?? "");
  const [term, setTerm] = useState("");
  const [kind, setKind] = useState("");
  const kinds = [...new Set(nodes.map((n) => n.kind))];
  const matches = (n: G) => (!kind || n.kind === kind) && `${n.label} ${n.detail} ${n.facts.map((f) => f.value).join(" ")}`.toLowerCase().includes(term.trim().toLowerCase());
  const filtered = nodes.filter(matches);
  const laid = useMemo(() => place(nodes, edges, new Set(issues.filter((i) => i.kind === "contradiction").map((i) => i.node))), [nodes, edges, issues]);
  const lines = useMemo<Edge[]>(() => edges.map((e) => ({ id: e.id, source: e.source, target: e.target, label: open === e.source || open === e.target ? e.relation.replaceAll("_", " ") : undefined, animated: false, style: { stroke: e.state === "CONFLICT" ? "var(--bad)" : open === e.source || open === e.target ? "var(--coral)" : undefined, strokeWidth: open === e.source || open === e.target ? 2 : 1 }, labelStyle: { fill: "var(--mist)", fontSize: 11 }, labelBgStyle: { fill: "var(--void)" } })), [edges, open]);
  const item = nodes.find((n) => n.id === open);
  const details = item ? (
    <>
      <p className="text-xs text-slate">{words(item.kind)}</p>
      <p className="font-display font-semibold break-words">{item.label}</p>
      {item.detail ? <p className="mt-1 text-[0.8125rem] text-mist">{item.detail}</p> : null}
      {item.facts.length ? <div className="mt-2"><Facts items={item.facts.map((f) => [f.label, <span key="v" className="break-words">{f.value}{f.page ? <span className="text-slate"> (page {f.page})</span> : null}</span>])} /></div> : null}
      {item.link ? <Link href={item.link} className="link mt-2 inline-block text-[0.8125rem] font-medium">Open</Link> : null}
    </>
  ) : null;
  return (
    <div className="space-y-4">
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] [&>section]:h-full">
          {wheel}
          <Panel title="Needs attention">{issues.length ? <ul className="space-y-2.5">{issues.map((i, k) => <li key={k}><button type="button" className="text-left text-[0.8125rem] hover:underline" onClick={() => setOpen(i.node)}><Status plain state={i.kind === "contradiction" ? "CONFLICTING" : "MISSING"} label={words(i.kind)} /><span className="mt-0.5 block">{i.text}</span></button></li>)}</ul> : <p className="text-mist">No contradictions and no missing links.</p>}</Panel>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="mr-auto text-base font-semibold">Every part and link</h2>
          <Input type="search" aria-label="Search the graph" placeholder="Search names, values and quotes" className="!w-72 max-w-full" value={term} onChange={(e) => setTerm(e.target.value)} />
          <Select aria-label="Kind of part" className="!w-auto" value={kind} onChange={(e) => setKind(e.target.value)}><option value="">Every kind</option>{kinds.map((k) => <option key={k} value={k}>{words(k)}</option>)}</Select>
          {term || kind ? <span aria-live="polite" className="text-[0.8125rem] text-slate">{filtered.length} of {nodes.length} parts</span> : null}
        </div>
        <div className="panel h-[78dvh] min-h-[30rem] overflow-hidden" role="region" aria-label="Methodology graph. The same content is listed in the table below.">
          <ReactFlow nodes={laid.map((n) => ({ ...n, selected: n.id === open, style: { opacity: matches(n.data.item) ? 1 : 0.2 } }))} edges={lines} nodeTypes={nodeTypes} onNodeClick={(_, n) => setOpen(n.id)} nodesDraggable={false} nodesConnectable={false} fitView fitViewOptions={{ padding: 0.06, minZoom: 0.5, maxZoom: 1 }} minZoom={0.15} proOptions={{ hideAttribution: false }}>
            <Background gap={26} color="var(--line)" /><Controls showInteractive={false} />
            {item ? <Overlay position="top-right" className="max-h-[70%] w-72 overflow-y-auto rounded-lg border border-line-strong bg-raised p-4 max-lg:!hidden">{details}</Overlay> : null}
          </ReactFlow>
        </div>
        {item ? <Panel title="Selected part" className="lg:hidden">{details}</Panel> : null}
        <Panel title="All parts" flush>
          <Table label="Parts of the graph" head={["Part", "Kind", "Detail", "State"]}>{filtered.map((n) => <tr key={n.id}><td><button type="button" className="link text-left font-medium" onClick={() => { setOpen(n.id); }}>{n.label}</button></td><td>{words(n.kind)}</td><td className="text-mist">{n.detail}</td><td>{n.state === "OK" ? "—" : <Status plain state={n.state === "CONFLICT" ? "CONFLICTING" : n.state} />}</td></tr>)}</Table>
        </Panel>
    </div>
  );
}

export default function GraphPage() {
  const { id } = useParams<{ id: string }>();
  const query = useApi<S<"GraphOut">>(`/projects/${id}/graph`, { staleTime: 60_000 });
  const o = useApi<S<"OverviewOut">>(`/projects/${id}/overview`, { staleTime: 4000 }).data;
  return (
    <>
      <PageHeader title="Knowledge graph" note="How the paper's claims connect to data, code, experiments and decisions." />
      <Load query={query} rows={8}>{(g) => g.nodes.length > 1 ? <Graph g={g} wheel={o ? <Wheel name={o.project.name} items={spokes(o.board as unknown as Board, o.paper as { title: string; authors: string[]; year: number | null } | null, o.latest_verification as Decision | null, `/app/projects/${id}`)} /> : null} /> : <Empty title="Nothing to connect yet">The graph grows as soon as a paper has been read.</Empty>}</Load>
    </>
  );
}
