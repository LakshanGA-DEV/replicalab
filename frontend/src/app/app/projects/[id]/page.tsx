"use client";

import { AlertTriangle, ArrowRight, Check, Circle, CircleDot } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { MetricComparison, type Comparison } from "@/components/charts";
import { cx, Facts, LinkButton, Load, More, Notice, Panel, Status } from "@/components/ui";
import type { S } from "@/lib/api";
import { useApi } from "@/lib/hooks";

type Latest = { id: string; outcome: string; rationale: string; audit_verdict: string; comparisons: Comparison[]; experiment_id: string; experiment_number: number; criteria: { label: string; state: string; level: string }[] };
const icons = { done: Check, current: CircleDot, todo: Circle, problem: AlertTriangle };
const tones = { done: "text-good", current: "text-[var(--magenta-text)]", todo: "text-slate", problem: "text-bad" };

export default function Overview() {
  const { id } = useParams<{ id: string }>();
  const root = `/app/projects/${id}`;
  const query = useApi<S<"OverviewOut">>(`/projects/${id}/overview`, { refetchInterval: 4000 });
  return (
    <Load query={query} rows={8}>{(o) => {
      const v = o.latest_verification as Latest | null;
      const next = o.steps.find((s) => s.state === "current" || s.state === "problem");
      const paper = o.paper as { title: string; authors: string[]; year: number | null; state: string } | null;
      const data = o.dataset as { name: string; rows: number; columns: number; target: string; warnings: number } | null;
      const repo = o.repository as { name: string; commit: string; mismatches: number } | null;
      const failed = v?.criteria.filter((c) => c.state !== "PASSED") ?? [];
      return (
        <>
          <header className="mb-6">
            <h1 className="max-w-[60ch] text-2xl font-semibold tracking-tight sm:text-[1.75rem]">{paper?.title || o.project.name}</h1>
            <p className="mt-1.5 text-mist">{paper?.authors.length ? `${paper.authors.slice(0, 6).join(", ")}${paper.authors.length > 6 ? " and others" : ""}${paper.year ? `, ${paper.year}` : ""}` : o.project.objective || "Add a paper to begin."}</p>
          </header>
          <ol className="panel mb-5 grid overflow-hidden sm:grid-cols-5">
            {o.steps.map((s) => {
              const Icon = icons[s.state];
              return (
                <li key={s.key} className="border-b border-line last:border-0 sm:border-r sm:border-b-0">
                  <Link href={s.link} className={cx("flex h-full items-start gap-3 px-4 py-3.5 hover:bg-raised/70 sm:flex-col sm:gap-2", s === next && "bg-raised/60")}>
                    <Icon size={18} aria-hidden className={cx("mt-0.5 shrink-0", tones[s.state])} />
                    <span className="min-w-0"><span className="block font-semibold">{s.label}<span className="sr-only"> ({s.state})</span></span><span className="block text-xs break-words text-mist">{s.detail}</span></span>
                  </Link>
                </li>
              );
            })}
          </ol>
          {next ? <div className="mb-5"><Notice tone={next.state === "problem" ? "bad" : "ask"} title={`Next: ${next.label}`} action={<LinkButton small tone="primary" href={next.link} icon={ArrowRight}>Open</LinkButton>}>{next.detail}</Notice></div> : null}
          <div className="grid gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
            <div className="space-y-5">
              {v ? (
                <Panel title={<span className="flex flex-wrap items-center gap-3">Latest decision <Status state={v.outcome} /></span>} note={`Experiment #${v.experiment_number}`} action={<More href={`${root}/verification`}>Verification</More>}>
                  <p className="mb-5 max-w-[72ch]">{v.rationale}</p>
                  <MetricComparison rows={v.comparisons} />
                </Panel>
              ) : (
                <Panel title="No decision yet"><p className="text-mist">The comparison with the published results appears here when an experiment has finished.</p></Panel>
              )}
            </div>
            <div className="space-y-5">
              {v ? (
                <Panel title="Checks" note={`${v.criteria.length - failed.length} of ${v.criteria.length} passed`}>
                  <ul className="space-y-2">{(failed.length ? failed : v.criteria.slice(0, 6)).map((c) => <li key={c.label} className="flex items-center justify-between gap-3"><span>{c.label}</span><Status plain state={c.state} /></li>)}</ul>
                  <div className="mt-4 border-t border-line pt-3"><Status state={v.audit_verdict || "PENDING"} plain /></div>
                </Panel>
              ) : null}
              <Panel title="Material">
                <Facts items={[
                  ["Dataset", data ? <Link key="d" className="link" href={`${root}/datasets`}>{data.name}</Link> : "Not attached"],
                  ...(data ? ([["Size", `${data.rows.toLocaleString("en-US")} rows, ${data.columns} columns`], ["Leakage warnings", data.warnings ? <Status key="w" plain state="WARNING" label={String(data.warnings)} /> : "None"]] as [string, React.ReactNode][]) : []),
                  ["Code", repo ? <Link key="r" className="link" href={`${root}/repository`}>{repo.name}{repo.commit ? ` @ ${repo.commit.slice(0, 7)}` : ""}</Link> : "Not attached"],
                  ...(repo ? ([["Differences from the paper", repo.mismatches ? <Status key="m" plain state="MISMATCH" label={String(repo.mismatches)} /> : "None found"]] as [string, React.ReactNode][]) : []),
                  ["Experiments", o.counts.experiments ?? 0],
                ]} />
              </Panel>
              {o.project.objective && paper ? <Panel title="Objective"><p className="text-mist">{o.project.objective}</p></Panel> : null}
            </div>
          </div>
        </>
      );
    }}</Load>
  );
}
