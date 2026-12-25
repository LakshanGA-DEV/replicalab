"use client";

import { Ban, Copy, Download, Play, RotateCw } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { ConfusionMatrix, Lines, RunSpread, Scatter } from "@/components/charts";
import { Comments, Reviews, Split } from "@/components/project-parts";
import { ProtocolDialog, ProtocolFacts } from "@/components/protocol";
import { Button, Checkbox, Code, cx, Dialog, Digest, Empty, Facts, isRunning, LinkButton, Load, More, Notice, Num, PageHeader, Panel, Select, Status, Table, Tabs } from "@/components/ui";
import { api, ApiError, message, type S } from "@/lib/api";
import { joinArguments, type Config, type Estimate, type Limits, type Origin } from "@/lib/config";
import { between, bytes, duration, metric, value, when, words } from "@/lib/format";
import { useApi, useMetrics, useProject, useSend } from "@/lib/hooks";

type X = S<"ExperimentOut">;
type Run = S<"RunOut">;
type Plan = { steps: { title: string; detail: string }[]; origins: Record<string, Origin>; gaps: string[]; changes_from_paper: string[]; reconstructed: boolean; expected_outputs: string[]; image: string };

function Approval({ e, project }: { e: X; project: string }) {
  const { can } = useProject(project);
  const [writing, setWriting] = useState(false);
  const [chosen, setChosen] = useState("");
  const [cost, setCost] = useState(false);
  const protocols = useApi<S<"ProtocolOut">[]>(`/projects/${project}/protocols`);
  const locked = protocols.data?.filter((p) => p.locked_at) ?? [];
  const p = locked.find((x) => x.id === chosen) ?? locked[0];
  const approve = useSend(() => api(`/projects/${project}/experiments/${e.id}/approve`, { json: { protocol_id: p!.id, accept_cost: cost } }), { text: "Approved. The experiment is in the queue.", quiet: true });
  const needsCost = approve.error instanceof ApiError && approve.error.code === "cost_confirmation_required";
  if (!can("execute")) return <Notice tone="ask" title="Waiting for approval">A researcher, administrator or owner has to approve this experiment.</Notice>;
  return (
    <section aria-labelledby="approve" className="panel border-magenta/50">
      <header className="px-5 pt-4 pb-3"><h2 id="approve" className="text-base font-semibold">Approve this experiment</h2><p className="mt-0.5 max-w-[68ch] text-[0.8125rem] text-mist">You approve exactly this configuration and these criteria. Both are stored with a checksum.</p></header>
      <div className="px-5 pb-5">
        <Load query={protocols} rows={3}>{() => p ? (
          <>
            <div className="mb-4 flex flex-wrap items-center gap-2">
              {locked.length > 1 ? <Select aria-label="Criteria" className="!w-auto" value={p.id} onChange={(x) => setChosen(x.target.value)}>{locked.map((x) => <option key={x.id} value={x.id}>Criteria version {x.version}</option>)}</Select> : <span className="font-medium">Criteria version {p.version}</span>}
              <span className="text-[0.8125rem] text-slate">Locked {when(p.locked_at)}</span>
              <Button small className="ml-auto" onClick={() => setWriting(true)}>Revise the criteria</Button>
            </div>
            <ProtocolFacts p={p} project={project} />
            {needsCost ? <div className="mt-4 rounded-md border border-warn/40 bg-warn/10 p-4"><p className="mb-3">{message(approve.error)}</p><Checkbox label="I accept this cost" checked={cost} onChange={(x) => setCost(x.target.checked)} /></div> : approve.error ? <div className="mt-4"><Notice tone="bad">{message(approve.error)}</Notice></div> : null}
            <div className="mt-5 flex justify-end"><Button tone="primary" icon={Play} busy={approve.isPending} disabled={needsCost && !cost} onClick={() => approve.mutate()}>Approve and run {e.config.seeds ? (e.config.seeds as number[]).length : ""} times</Button></div>
          </>
        ) : <Empty title="Set the criteria first" action={<Button tone="primary" onClick={() => setWriting(true)}>Set the criteria</Button>}>What counts as reproduced has to be fixed before the first run.</Empty>}</Load>
      </div>
      {writing ? <ProtocolDialog project={project} parent={p ?? null} runs={(e.config.seeds as number[]).length} close={() => setWriting(false)} done={(made) => { setChosen(made.id); setWriting(false); }} /> : null}
    </section>
  );
}

function Logs({ project, e, run, close }: { project: string; e: X; run: Run; close: () => void }) {
  const live = isRunning(run.state);
  const query = useApi<S<"LogOut">>(`/projects/${project}/experiments/${e.id}/runs/${run.id}/logs`, { refetchInterval: live ? 1500 : false });
  const usage = run.usage as { wall_seconds?: number; cpu_seconds?: number; peak_memory_mb?: number };
  return (
    <Dialog side open onClose={close} title={`Run with seed ${run.seed}`}>
      <div className="space-y-5">
        <Facts items={[["State", <Status key="s" plain state={run.state} />], ["Exit code", run.exit_code ?? "—"], ["Attempt", run.attempt], ["Duration", duration(usage.wall_seconds)], ["CPU time", duration(usage.cpu_seconds)], ["Peak memory", usage.peak_memory_mb ? `${Math.round(usage.peak_memory_mb)} MB` : "—"]]} />
        {run.failure ? <Notice tone="bad">{run.failure}</Notice> : null}
        <Load query={query}>{(l) => <><div><h3 className="mb-1.5 text-sm font-semibold">Output</h3><Code label="Standard output">{l.stdout}</Code></div>{l.stderr ? <div><h3 className="mb-1.5 text-sm font-semibold">Errors and warnings</h3><Code label="Standard error">{l.stderr}</Code></div> : null}</>}</Load>
        {run.artifacts.length ? <div><h3 className="mb-1.5 text-sm font-semibold">Files</h3><ul className="divide-y divide-line">{run.artifacts.map((a) => <li key={a.id} className="flex items-center gap-3 py-2"><a className="link inline-flex min-w-0 items-center gap-1.5 break-all" href={`/api/v1/projects/${project}/artifacts/${a.id}`} download><Download size={14} aria-hidden className="shrink-0" />{a.name}</a><span className="ml-auto text-xs whitespace-nowrap text-slate">{bytes(a.size)}</span><Digest value={a.digest} length={8} /></li>)}</ul></div> : null}
      </div>
    </Dialog>
  );
}

function Diagnostics({ project, e }: { project: string; e: X }) {
  const runs = e.runs.filter((r) => r.state === "COMPLETED" && r.artifacts.some((a) => a.kind === "predictions"));
  const [run, setRun] = useState(runs[0]?.id ?? "");
  const query = useApi<{ task: string; n: number; positive?: string; labels?: string[]; confusion?: number[][]; roc?: [number, number][]; pr?: [number, number][]; base_rate?: number; points?: [number, number][] }>(run ? `/projects/${project}/experiments/${e.id}/diagnostics?run_id=${run}` : null, { staleTime: Infinity });
  if (!runs.length) return null;
  return (
    <Panel title="Predictions in detail" action={<Select aria-label="Run" className="!h-8 !w-auto" value={run} onChange={(x) => setRun(x.target.value)}>{runs.map((r) => <option key={r.id} value={r.id}>Seed {r.seed}</option>)}</Select>}>
      <Load query={query}>{(d) => d.task === "regression" && d.points ? <Scatter points={d.points} /> : (
        <div className="grid gap-6 lg:grid-cols-2">
          {d.labels && d.confusion ? <ConfusionMatrix labels={d.labels} counts={d.confusion} /> : null}
          {d.roc?.length ? <Lines title="ROC curve" note={`Positive class: ${d.positive}`} x="x" xLabel="False positive rate" yLabel="True positive rate" domain={[0, 1]} diagonal data={d.roc.map(([x, y]) => ({ x, y }))} series={[{ key: "y", name: "Reproduced model" }]} /> : null}
          {d.pr?.length ? <Lines title="Precision and recall" note={`Positive class: ${d.positive}`} x="x" xLabel="Recall" yLabel="Precision" domain={[0, 1]} base={d.base_rate} data={d.pr.map(([x, y]) => ({ x, y }))} series={[{ key: "y", name: "Reproduced model" }]} /> : null}
          {!d.roc?.length ? <p className="self-center text-mist">No ROC or precision-recall curve: the run saved no class probabilities.</p> : null}
        </div>
      )}</Load>
    </Panel>
  );
}

function Curves({ project, e }: { project: string; e: X }) {
  const query = useApi<S<"CurvePoint">[]>(e.started_at ? `/projects/${project}/experiments/${e.id}/curves` : null, { refetchInterval: isRunning(e.state) ? 3000 : false });
  const [seed, setSeed] = useState<number | null>(null);
  const seeds = [...new Set(query.data?.map((p) => p.seed) ?? [])];
  const shown = seed ?? seeds[0];
  const charts = useMemo(() => {
    const mine = query.data?.filter((p) => p.seed === shown) ?? [];
    const table = new Map<number, Record<string, number | null>>();
    for (const p of mine) table.set(p.step, { ...(table.get(p.step) ?? { step: p.step }), [p.name]: p.value });
    const names = [...new Set(mine.map((p) => p.name))];
    const loss = names.filter((n) => /loss/i.test(n));
    return { rows: [...table.values()].sort((a, b) => a.step! - b.step!), groups: [["Loss", loss], ["Metrics during training", names.filter((n) => !loss.includes(n))]] as [string, string[]][] };
  }, [query.data, shown]);
  if (!seeds.length) return null;
  return (
    <Panel title="Training" action={seeds.length > 1 ? <Select aria-label="Seed" className="!h-8 !w-auto" value={shown} onChange={(x) => setSeed(Number(x.target.value))}>{seeds.map((s) => <option key={s} value={s}>Seed {s}</option>)}</Select> : null}>
      <div className="grid gap-6 lg:grid-cols-2">{charts.groups.filter(([, n]) => n.length).map(([title, names]) => <Lines key={title} title={title} x="step" xLabel="Epoch" yLabel={title === "Loss" ? "Loss" : "Value"} data={charts.rows} series={names.slice(0, 4).map((n) => ({ key: n, name: words(n), dashed: /val/i.test(n) }))} />)}</div>
    </Panel>
  );
}

function Results({ e, project }: { e: X; project: string }) {
  const names = useMetrics(project);
  const done = e.runs.filter((r) => r.state === "COMPLETED");
  const keys = [...new Set(done.flatMap((r) => r.metrics.filter((m) => m.value !== null).map((m) => m.metric)))];
  const [open, setOpen] = useState("");
  if (!keys.length) return null;
  const key = keys.includes(open) ? open : keys[0]!;
  const values = done.flatMap((r) => r.metrics.filter((m) => m.metric === key && m.value !== null).map((m) => ({ seed: String(r.seed), value: m.value! })));
  return (
    <Panel title="Measured results" note="Calculated by ReplicaLab from the saved predictions, not taken from the code's own output." action={<Select aria-label="Metric" className="!h-8 !w-auto" value={key} onChange={(x) => setOpen(x.target.value)}>{keys.map((k) => <option key={k} value={k}>{names.name(k)}</option>)}</Select>}>
      <RunSpread title={`${names.name(key)} of every run`} isFraction={names.isFraction(key)} groups={[{ name: `#${e.number}`, values, mean: values.reduce((a, v) => a + v.value, 0) / values.length }]} />
      {names.find(key) ? <p className="mt-3 text-[0.8125rem] text-mist">{names.find(key)!.definition} <span className="font-mono text-xs text-slate">{names.find(key)!.formula}</span></p> : null}
    </Panel>
  );
}

function Configuration({ e }: { e: X }) {
  const [tab, setTab] = useState<"plan" | "values" | "environment" | "history">("plan");
  const plan = e.plan as unknown as Plan;
  const c = e.config as unknown as Config;
  const l = e.limits as unknown as Limits;
  const env = e.environment;
  const hardware = env?.hardware as { cpu?: string; cpu_count?: number; platform?: string; gpu?: string | null } | undefined;
  return (
    <Panel flush>
      <div className="px-5 pt-3"><Tabs label="Details" value={tab} onChange={setTab} items={[{ value: "plan", label: "Plan" }, { value: "values", label: "Configuration" }, { value: "environment", label: "Environment" }, { value: "history", label: "History" }]} /></div>
      {tab === "plan" ? (
        <div className="space-y-5 p-5">
          <ol className="space-y-3">{plan.steps.map((s, i) => <li key={s.title} className="flex gap-3"><span className="tnum grid size-6 shrink-0 place-items-center rounded-full border border-line-strong text-xs text-slate">{i + 1}</span><span><span className="block font-medium">{s.title}</span><span className="text-mist">{s.detail}</span></span></li>)}</ol>
          {plan.gaps.length ? <div><h3 className="mb-1.5 text-sm font-semibold">Left open by the paper</h3><ul className="list-disc space-y-1 pl-5 text-mist">{plan.gaps.map((g) => <li key={g}>{g}</li>)}</ul></div> : null}
          {plan.changes_from_paper.length ? <div><h3 className="mb-1.5 text-sm font-semibold">Changed by you</h3><ul className="list-disc space-y-1 pl-5 font-mono text-xs text-mist">{plan.changes_from_paper.map((g) => <li key={g}>{g}</li>)}</ul></div> : null}
          <div><h3 className="mb-1.5 text-sm font-semibold">Checks before the start</h3><ul className="space-y-1.5">{(e.preflight as { key: string; label: string; state: string; detail: string }[]).map((p) => <li key={p.key} className="grid gap-x-3 sm:grid-cols-[8.5rem_9rem_1fr] sm:items-start"><Status plain state={p.state} /><span>{p.label}</span><span className="text-mist">{p.detail}</span></li>)}</ul></div>
        </div>
      ) : tab === "values" ? (
        c.framework === "repository" ? <div className="p-5"><Facts items={[["Script", <code key="s" className="font-mono text-xs">{c.entrypoint}</code>], ["Arguments", <code key="a" className="font-mono text-xs break-all">{joinArguments(c.arguments)}</code>], ["Seeds", c.seeds.join(", ")], ["SHA-256", <Digest key="d" value={e.config_digest} />]]} /></div>
        : <><Table label="Configuration" head={["Setting", "Value", "Paper", "Origin", "Note"]}>{Object.entries(plan.origins).map(([k, o]) => <tr key={k}><td className="font-mono text-xs">{k.replace("model.parameters.", "")}</td><td className="font-medium break-words">{o.value === null ? "library default" : value(o.value)}</td><td className="text-orange">{value(o.paper_value)}</td><td><Status plain state={o.origin} /></td><td className="min-w-52 text-mist">{o.note}</td></tr>)}</Table><p className="px-5 py-3 text-xs text-slate">Configuration SHA-256: <Digest value={e.config_digest} length={24} /></p></>
      ) : tab === "environment" ? (
        env ? <div className="grid gap-x-10 gap-y-5 p-5 md:grid-cols-2">
          <Facts items={[["Isolation", env.isolation === "docker" ? "Container without network" : "Process (development only)"], ["Image", <span key="i" className="font-mono text-xs break-all">{env.image}</span>], ["Image digest", <Digest key="d" value={env.image_digest} />], ["Python", env.python_version], ["Processor", hardware?.cpu ?? "—"], ["Platform", <span key="p" className="text-xs break-all">{hardware?.platform ?? "—"}</span>], ["GPU", hardware?.gpu ?? "None"]]} />
          <Facts items={[...Object.entries(env.packages as Record<string, string>).map(([k, v]) => [k, <span key={k} className="font-mono text-xs">{v}</span>] as [string, React.ReactNode]), ["CPU limit", `${l.cpus} cores`], ["Memory limit", `${l.memory_mb} MB`], ["Time limit", `${duration(l.timeout_seconds)} per run`]]} />
        </div> : <div className="p-5"><p className="mb-3 text-mist">Recorded when the first run starts. These limits will apply:</p><Facts items={[["CPU", `${l.cpus} cores`], ["Memory", `${l.memory_mb} MB`], ["Time", `${duration(l.timeout_seconds)} per run`], ["Disk", `${l.disk_mb} MB`], ["Network", "Off"]]} /></div>
      ) : (
        <ol className="space-y-3 p-5">{e.history.map((h, i) => <li key={i} className="grid gap-x-4 sm:grid-cols-[11rem_minmax(0,1fr)_auto]"><Status plain state={h.to_state} /><span className="min-w-0"><span className="break-words">{h.reason}</span></span><span className="text-xs whitespace-nowrap text-slate">{h.actor}, {when(h.created_at)}</span></li>)}</ol>
      )}
    </Panel>
  );
}

function Runs({ e, project }: { e: X; project: string }) {
  const names = useMetrics(project);
  const [open, setOpen] = useState<string | null>(null);
  const protocols = useApi<S<"ProtocolOut">[]>(`/projects/${project}/protocols`);
  const targets = (protocols.data?.find((p) => p.id === e.protocol_id)?.definition as { metrics?: { metric: string }[] } | undefined)?.metrics?.map((m) => m.metric) ?? [];
  const run = e.runs.find((r) => r.id === open);
  if (!e.runs.length) return null;
  const ended = e.runs.filter((r) => !["PENDING", "RUNNING"].includes(r.state)).length;
  return (
    <Panel title="Runs" note={isRunning(e.state) ? `${ended} of ${e.runs.length} finished` : undefined} flush>
      {isRunning(e.state) ? <div className="mx-5 mb-4 flex gap-1" role="progressbar" aria-label="Runs finished" aria-valuemin={0} aria-valuemax={e.runs.length} aria-valuenow={ended}>{e.runs.map((r) => <span key={r.id} className={cx("h-1.5 flex-1 rounded-full", r.state === "COMPLETED" ? "bg-blue" : r.state === "RUNNING" ? "live-dot bg-blue/60" : r.state === "PENDING" ? "bg-raised" : "bg-bad")} />)}</div> : null}
      <Table dense label="Runs" head={["Seed", "State", ...targets.map((t) => ({ text: names.name(t), right: true })), { text: "Duration", right: true }, { text: "Memory", right: true }, ""]}>
        {e.runs.map((r) => {
          const usage = r.usage as { wall_seconds?: number; peak_memory_mb?: number };
          return <tr key={r.id}><td className="tnum font-mono">{r.seed}</td><td><Status plain state={r.state} />{r.failure ? <span className="block max-w-xs text-xs text-mist">{r.failure}</span> : null}</td>{targets.map((t) => { const m = r.metrics.find((x) => x.metric === t); return <Num key={t}><span title={m?.note}>{metric(m?.value, names.isFraction(t))}</span></Num>; })}<Num>{usage.wall_seconds ? duration(usage.wall_seconds) : r.started_at ? between(r.started_at, r.finished_at) : "—"}</Num><Num>{usage.peak_memory_mb ? `${Math.round(usage.peak_memory_mb)} MB` : "—"}</Num><td className="text-right">{r.started_at ? <button type="button" className="link font-medium" onClick={() => setOpen(r.id)}>Logs<span className="sr-only"> of seed {r.seed}</span></button> : null}</td></tr>;
        })}
      </Table>
      {run ? <Logs project={project} e={e} run={run} close={() => setOpen(null)} /> : null}
    </Panel>
  );
}

export default function ExperimentPage() {
  const { id, eid } = useParams<{ id: string; eid: string }>();
  const router = useRouter();
  const { can } = useProject(id);
  const [stopping, setStopping] = useState(false);
  const query = useApi<X>(`/projects/${id}/experiments/${eid}`, { refetchInterval: (q) => (q.state.data && (isRunning(q.state.data.state) || (q.state.data.state === "COMPLETED" && !q.state.data.outcome)) ? 1200 : false) });
  const cancel = useSend(() => api(`/projects/${id}/experiments/${eid}/cancel`, { method: "POST" }), { text: "Cancellation requested.", then: () => setStopping(false) });
  const recheck = useSend(() => api(`/projects/${id}/experiments/${eid}/validate`, { method: "POST" }));
  const report = useSend((v: string) => api(`/projects/${id}/reports`, { json: { verification_id: v } }), { text: "Report created.", then: () => router.push(`/app/projects/${id}/reports`) });
  const verifications = useApi<S<"VerificationOut">[]>(query.data?.outcome ? `/projects/${id}/verifications` : null, {
    // The second check is stored a moment after the decision.
    refetchInterval: (q) => (q.state.data?.find((v) => v.experiment_id === eid)?.audit_verdict ? false : 2000),
  });
  return (
    <Load query={query} rows={10}>{(e) => {
      const active = isRunning(e.state);
      const verdict = verifications.data?.find((v) => v.experiment_id === e.id);
      const estimate = e.estimate as unknown as Estimate;
      return (
        <>
          <PageHeader title={<>#{e.number} {e.name}</>} note={e.change_note || ((e.plan as unknown as Plan).reconstructed ? "Reconstruction from the paper, not the authors' code." : "The authors' code, unchanged.")}
            actions={<>
              {can("edit") ? <LinkButton icon={Copy} href={`/app/projects/${id}/experiments/new?from=${e.id}`}>Make a new version</LinkButton> : null}
              {e.state === "BLOCKED" && can("edit") ? <Button icon={RotateCw} busy={recheck.isPending} onClick={() => recheck.mutate()}>Check again</Button> : null}
              {(active || ["APPROVAL_REQUIRED", "BLOCKED"].includes(e.state)) && can("execute") ? <Button tone="danger" icon={Ban} disabled={e.cancel_requested} onClick={() => setStopping(true)}>{e.cancel_requested ? "Stopping" : "Cancel"}</Button> : null}
            </>} />
          <Split aside={
            <>
              <Panel title="Status">
                <div className="mb-3 flex flex-wrap items-center gap-2"><Status state={e.state} />{e.outcome ? <Status state={e.outcome} /> : null}</div>
                {e.state_reason ? <p className="mb-3 text-mist">{e.state_reason}</p> : null}
                <Facts items={[...(e.queue_position ? [["Place in the queue", e.queue_position] as [string, number]] : []), ["Created", when(e.created_at)], ["Approved", when(e.approved_at)], ["Started", when(e.started_at)], ["Duration", e.started_at ? between(e.started_at, e.finished_at) : "—"], ["Estimated CPU time", estimate.cpu_seconds === null || estimate.cpu_seconds === undefined ? "Unknown" : `About ${duration(estimate.cpu_seconds)}`]]} />
              </Panel>
              <Reviews project={id} type="experiment" subject={e.id} />
              <Comments project={id} type="experiment" subject={e.id} />
            </>
          }>
            {e.state === "BLOCKED" ? <Notice tone="bad" title="A prerequisite is missing">{e.state_reason}</Notice> : null}
            {e.state === "FAILED" || e.state === "TIMED_OUT" ? <Notice tone="bad" title={e.state === "FAILED" ? "The experiment failed" : "The time limit was reached"}>{e.state_reason} This says nothing about the paper.</Notice> : null}
            {e.state === "APPROVAL_REQUIRED" ? <Approval e={e} project={id} /> : null}
            {verdict ? (
              <Panel title="Decision" action={<span className="flex flex-wrap items-center gap-3"><More href={`/app/projects/${id}/verification?id=${verdict.id}`}>Open the verification</More>{can("edit") ? <Button small busy={report.isPending} onClick={() => report.mutate(verdict.id)}>Create a report</Button> : null}</span>}>
                <div className="flex flex-wrap items-center gap-2"><Status state={verdict.outcome} />{verdict.audit_verdict ? <Status plain state={verdict.audit_verdict} /> : null}</div><p className="mt-2 max-w-[72ch]">{verdict.rationale}</p>
              </Panel>
            ) : null}
            <Runs e={e} project={id} />
            <Results e={e} project={id} />
            <Curves project={id} e={e} />
            {e.state === "COMPLETED" ? <Diagnostics project={id} e={e} /> : null}
            <Configuration e={e} />
          </Split>
          <Dialog open={stopping} onClose={() => setStopping(false)} title="Cancel this experiment?" footer={<><Button tone="ghost" onClick={() => setStopping(false)}>Keep it</Button><Button tone="danger" busy={cancel.isPending} onClick={() => cancel.mutate()}>Cancel the experiment</Button></>}>
            <p>{active ? "Running containers are stopped. Finished runs stay in the history, but there is no decision." : "The plan stays in the history."} You can make a new version at any time.</p>
          </Dialog>
        </>
      );
    }}</Load>
  );
}
