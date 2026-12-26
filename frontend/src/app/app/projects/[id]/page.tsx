"use client";

import { ArrowRight, FileText } from "lucide-react";
import { useParams } from "next/navigation";
import { Checks, Code, ConfidenceCard, Density, Methodology, MetricCard, PairedBars, Provenance, Runs, spokes, Summary, Trail, Verdict, Wheel, Workflow, type Decision } from "@/components/board";
import { MetricComparison } from "@/components/charts";
import { cx, LinkButton, Load, Notice, Panel } from "@/components/ui";
import type { S } from "@/lib/api";
import type { Board, Stage } from "@/lib/board";
import { useApi } from "@/lib/hooks";

export default function Overview() {
  const { id } = useParams<{ id: string }>();
  const root = `/app/projects/${id}`;
  const query = useApi<S<"OverviewOut">>(`/projects/${id}/overview`, { refetchInterval: 4000 });
  const experiments = useApi<S<"ExperimentCard">[]>(`/projects/${id}/experiments`, { refetchInterval: 8000 });
  return (
    <Load query={query} rows={8}>{(o) => {
      const v = o.latest_verification as Decision | null;
      const board = o.board as unknown as Board;
      const next = o.steps.find((s) => s.state === "current" || s.state === "problem");
      const paper = o.paper as { title: string; authors: string[]; year: number | null } | null;
      const last = o.latest_experiment as { id: string } | null;
      const cards = v?.comparisons.slice(0, 4) ?? [];
      const first = v?.comparisons[0];
      const other = v?.comparisons.filter((c) => !c.is_fraction) ?? [];
      const wide = { 1: "xl:grid-cols-[minmax(0,1.9fr)_minmax(0,1fr)_minmax(0,1.3fr)]", 2: "xl:grid-cols-[minmax(0,1.9fr)_repeat(2,minmax(0,1fr))_minmax(0,1.3fr)]", 3: "xl:grid-cols-[minmax(0,1.9fr)_repeat(3,minmax(0,1fr))_minmax(0,1.35fr)]", 4: "xl:grid-cols-[minmax(0,2fr)_repeat(4,minmax(0,1fr))_minmax(0,1.4fr)]" }[cards.length] ?? "";
      return (
        <div className="flex flex-col gap-4">
          {next ? <Notice tone={next.state === "problem" ? "bad" : "ask"} title={`Next: ${next.label}`} action={<LinkButton small tone="primary" href={next.link} icon={ArrowRight}>Open</LinkButton>}>{next.detail}</Notice> : null}
          {/* On a phone the numbers come first and the decision closes the page, as on the design board. */}
          <div className={cx("grid gap-4 max-sm:contents sm:grid-cols-4", wide)}>
            <Verdict className={cx("max-sm:order-3 sm:col-span-4", cards.length > 0 && "xl:col-span-1")} outcome={v?.outcome} text={v ? v.rationale : "A decision follows from the first completed experiment."} />
            <div className="contents max-sm:order-1 max-sm:grid max-sm:grid-cols-2 max-sm:gap-3">
              {cards.map((c) => <MetricCard key={c.metric} c={c} />)}
              {first ? <div className={cx("[&>section]:h-full", cards.length % 2 === 0 && "max-sm:col-span-2", cards.length === 4 && "max-xl:sm:col-span-4", cards.length === 2 && "max-xl:sm:col-span-2", cards.length === 1 && "max-xl:sm:col-span-3")}><ConfidenceCard c={first} /></div> : null}
            </div>
          </div>
          <div className="grid gap-4 max-sm:contents xl:grid-cols-[minmax(0,1fr)_minmax(0,2.55fr)]">
            <div className="max-xl:order-2 max-sm:!order-6 [&>section]:h-full"><Summary paper={paper} board={board} root={root} v={v} /></div>
            <div className="flex min-w-0 flex-col gap-4 max-sm:contents">
              <div className="max-sm:order-2"><Workflow stages={o.workflow as unknown as Stage[]} logs={last ? `${root}/experiments/${v?.experiment_id ?? last.id}` : undefined} /></div>
              <div className="grid min-w-0 flex-1 gap-4 max-sm:order-5 lg:grid-cols-[minmax(0,1.85fr)_minmax(0,1fr)] [&>section]:h-full"><PairedBars rows={v?.comparisons ?? []} /><Checks v={v} root={root} /></div>
            </div>
          </div>
          {other.length ? <div className="max-sm:order-6"><Panel title="Results on their own scale"><MetricComparison rows={other} /></Panel></div> : null}
          <div className="grid gap-4 max-sm:order-7 lg:grid-cols-12 2xl:grid-cols-24 [&>div]:min-w-0 [&>div>section]:h-full">
            <div className="lg:col-span-5 2xl:col-span-9 2xl:row-span-2"><Wheel name={o.project.name} items={spokes(board, paper, v, root)} root={root} /></div>
            <div className="lg:col-span-7 2xl:col-span-15"><Methodology board={board} root={root} /></div>
            <div className="lg:col-span-4 2xl:col-span-8"><Provenance d={board.dataset} root={root} /></div>
            <div className="lg:col-span-4 2xl:col-span-7"><Code r={board.repository} root={root} /></div>
            <div className="lg:col-span-7 2xl:col-span-10"><Runs list={experiments.data ?? []} root={root} current={v?.experiment_id} /></div>
            <div className="lg:col-span-5 2xl:col-span-8"><Density c={first} /></div>
            <div className="max-2xl:lg:order-first max-2xl:lg:col-start-9 max-2xl:lg:col-end-13 max-2xl:lg:row-start-2 lg:col-span-4 2xl:col-span-6"><Trail events={board.events} root={root} /></div>
          </div>
          {v ? <LinkButton tone="primary" icon={FileText} className="order-4 w-full sm:hidden" href={`${root}/reports`}>View Full Report</LinkButton> : null}
        </div>
      );
    }}</Load>
  );
}
