"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Network } from "lucide-react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState, type ReactNode } from "react";
import { Split } from "@/components/project-parts";
import { Button, Checkbox, cx, Empty, Facts, Field, Input, LinkButton, Load, Notice, PageHeader, Panel, Select, Status, Textarea } from "@/components/ui";
import { api, ApiError, message, type S } from "@/lib/api";
import { joinArguments, LIMITS, parseArguments, parseSeeds, type Config, type Estimate, type Limits, type Origin } from "@/lib/config";
import { duration, value, words } from "@/lib/format";
import { useApi, useSend } from "@/lib/hooks";

type Options = Record<string, Record<string, { kind: string; choices?: string[]; min?: number; max?: number }>>;
const get = (o: unknown, path: string): unknown => path.split(".").reduce<unknown>((v, k) => (v as Record<string, unknown> | undefined)?.[k], o);
const put = <T,>(o: T, path: string, v: unknown): T => {
  const [head, ...rest] = path.split(".") as [string, ...string[]];
  return { ...o, [head]: rest.length ? put((o as Record<string, unknown>)[head] ?? {}, rest.join("."), v) : v } as T;
};
const networks = [
  ["mlp", "Fully connected", "Layers of units, each connected to the next. A solid start for tables."],
  ["resnet", "Residual network", "Blocks that add to their input. The shortcut keeps very deep networks trainable."],
  ["transformer", "Attention network", "Every column becomes a token, and attention lets the columns look at each other."],
  ["plain", "Deep, without shortcuts", "The residual network with its shortcuts removed. Useful as a comparison."],
] as const;
const schedules = [["constant", "Constant"], ["step", "Divide by 10 after 50% and 75%"], ["cosine", "Cosine down to zero"], ["warmup", "Warm-up, then decay"]] as const;
const number = (raw: string) => (raw.trim() === "" || !Number.isFinite(Number(raw)) ? null : Number(raw));

function Form({ project, draft, parent, dataset }: { project: string; draft: S<"DraftOut">; parent: S<"ExperimentOut"> | null; dataset: S<"DatasetVersionOut"> }) {
  const router = useRouter();
  const base = draft.config as unknown as Config;
  const before = parent?.config as unknown as Config | undefined;
  const start = before ? { ...before, training: { ...base.training, ...before.training } } : base;
  const options = draft.models as unknown as Options;
  const origins = draft.origins as unknown as Record<string, Origin>;
  const [c, setC] = useState<Config>(start);
  const [limits, setLimits] = useState<Limits>({ ...LIMITS, ...(start.framework === "pytorch" ? { memory_mb: 2048 } : {}), ...((parent?.limits as unknown as Limits) ?? {}) });
  const [seeds, setSeeds] = useState(start.seeds.join(", "));
  const [args, setArgs] = useState(joinArguments(start.arguments));
  const [layers, setLayers] = useState(start.training.hidden_layers.join(", "));
  const [name, setName] = useState(parent ? `Variation of #${parent.number}` : "Reconstruction from the paper");
  const [note, setNote] = useState("");
  const [snapshot, setSnapshot] = useState(parent?.snapshot_id ?? "");
  const [key] = useState(() => crypto.randomUUID());
  const repositories = useApi<S<"SnapshotOut">[]>(`/projects/${project}/repositories`);
  const repo = repositories.data?.find((r) => r.id === snapshot) ?? repositories.data?.[0];
  const parsedSeeds = parseSeeds(seeds);
  const own = c.framework === "repository";
  const columns = (dataset.profile as unknown as { columns: { name: string }[] }).columns.map((x) => x.name);
  const set = (path: string, v: unknown) => setC((old) => put(old, path, v));
  // Columns the dataset check warned about, unless they already serve to split the data.
  const analysis = dataset.analysis as unknown as { identifier_columns?: string[]; checks?: { key: string; data: { columns?: { column: string }[] } }[] };
  const leaks = analysis.checks?.find((x) => x.key === "target_leakage")?.data.columns?.map((x) => x.column) ?? [];
  const risky = [...new Set([...leaks, ...(analysis.identifier_columns ?? [])])].filter((x) => columns.includes(x) && x !== c.target && !c.drop_columns.includes(x) && ![c.split.group_column, c.split.time_column, c.split.split_column].includes(x));

  const send = useSend(() => api<S<"ExperimentOut">>(`/projects/${project}/experiments`, { json: {
    name, change_note: note, parent_id: parent?.id ?? null, dataset_version_id: dataset.id, snapshot_id: own ? repo?.id : null, idempotency_key: key, limits,
    config: { ...c, seeds: parsedSeeds ?? [], arguments: own ? parseArguments(args) : [], entrypoint: own ? c.entrypoint : "", training: { ...c.training, hidden_layers: layers.split(/[,\s]+/).filter(Boolean).map(Number) } },
  } }), { quiet: true, then: (e) => router.push(`/app/projects/${project}/experiments/${e.id}`) });
  const problems = send.error instanceof ApiError && Array.isArray(send.error.details) ? (send.error.details as { field: string; message: string }[]) : [];

  /** Shows where a value comes from, and what the paper says when it was changed. */
  const origin = (path: string): ReactNode => {
    const o = origins[path];
    const changed = JSON.stringify(get(c, path) ?? null) !== JSON.stringify(get(base, path) ?? null);
    if (changed) return <><Status plain state="USER" />{o?.paper_value !== null && o?.paper_value !== undefined ? <span className="text-coral"> Paper: {value(o.paper_value)}</span> : null}</>;
    if (!o) return null;
    return <><Status plain state={o.origin} />{o.note && o.origin !== "PAPER" ? <span> {o.note}</span> : null}</>;
  };
  const Pick = (path: string, label: string, choices: string[]) => <Field label={label} hint={origin(path)}>{(p) => <Select {...p} value={String(get(c, path) ?? "")} onChange={(e) => set(path, e.target.value)}>{choices.map((x) => <option key={x} value={x}>{words(x)}</option>)}</Select>}</Field>;
  const Num = (path: string, label: string, step = "any", optional = false) => <Field label={label} hint={origin(path)}>{(p) => <Input {...p} type="number" step={step} value={String(get(c, path) ?? "")} placeholder={optional ? "Library default" : undefined} onChange={(e) => set(path, number(e.target.value))} />}</Field>;
  const Column = (path: string, label: string) => <Field label={label}>{(p) => <Select {...p} value={String(get(c, path) ?? "")} onChange={(e) => set(path, e.target.value)}><option value="">Choose a column</option>{columns.map((x) => <option key={x}>{x}</option>)}</Select>}</Field>;
  const limit = (k: keyof Limits, label: string, hint?: string) => <Field label={label} hint={hint}>{(p) => <Input {...p} type="number" min={0} step="any" value={String(limits[k])} onChange={(e) => setLimits({ ...limits, [k]: number(e.target.value) ?? 0 })} />}</Field>;
  const setParameter = (k: string, v: unknown) => { const next = { ...c.model.parameters }; if (v === null || v === "") delete next[k]; else next[k] = v; set("model.parameters", next); };
  const t = c.training;
  const estimate = draft.estimate as unknown as Estimate;
  const scale = (parsedSeeds?.length ?? 0) / Math.max(1, estimate.runs);

  return (
    <form onSubmit={(e) => { e.preventDefault(); send.mutate(); }}>
      <Split aside={
        <div className="space-y-5 xl:sticky xl:top-20">
          <Panel title="Before you continue">
            <Facts items={[["Dataset", dataset.name], ["Target", dataset.target], ["Runs", parsedSeeds?.length ?? "—"], ["CPU time", own || estimate.cpu_seconds === null ? "Unknown for this code" : `About ${duration(estimate.cpu_seconds * scale)}`], ["Memory", estimate.memory_mb && !own ? `About ${estimate.memory_mb} MB` : `Up to ${limits.memory_mb} MB`], ["Network", "Off"]]} />
            <p className="mt-3 text-xs text-slate">{own ? `At most ${duration(limits.cpus * limits.timeout_seconds * (parsedSeeds?.length ?? 0))} of CPU time.` : estimate.note}</p>
            {problems.length ? <div className="mt-4"><Notice tone="bad" title="Please correct">{problems.map((p) => <p key={p.field + p.message}>{p.message}{p.field ? <span className="font-mono text-xs"> ({p.field})</span> : null}</p>)}</Notice></div> : send.error ? <div className="mt-4"><Notice tone="bad">{message(send.error)}</Notice></div> : null}
            <Button type="submit" tone="primary" icon={ArrowRight} className="mt-4 w-full" busy={send.isPending} disabled={!parsedSeeds || (own && !repo)}>Check this plan</Button>
            <p className="mt-2 text-center text-xs text-slate">Nothing runs before you approve it.</p>
          </Panel>
          {draft.gaps.length ? <Panel title="Open points" note="The paper leaves these open. They count in the final decision."><ul className="list-disc space-y-1.5 pl-4 text-[0.8125rem] text-mist">{draft.gaps.map((g) => <li key={g}>{g}</li>)}</ul></Panel> : null}
        </div>
      }>
        <Panel title="Experiment">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Name">{(p) => <Input {...p} required maxLength={160} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
            <Field label="What runs" hint={own ? "The authors' script runs unchanged." : "Built from the paper. This is not the authors' code."}>{(p) => <Select {...p} value={c.framework} onChange={(e) => { set("framework", e.target.value); if (e.target.value === "pytorch") setLimits((l) => ({ ...l, memory_mb: Math.max(l.memory_mb, 2048) })); if (e.target.value === "repository" && !c.entrypoint) set("entrypoint", (repo?.inspection as { entrypoints?: string[] } | undefined)?.entrypoints?.[0] ?? ""); }}><option value="sklearn">Template: scikit-learn</option><option value="pytorch">Template: PyTorch network</option><option value="repository" disabled={!repositories.data?.length}>The authors&apos; code{repositories.data?.length ? "" : " (none attached)"}</option></Select>}</Field>
            {parent ? <Field className="sm:col-span-2" label="What do you change, and why?">{(p) => <Textarea {...p} required maxLength={2000} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />}</Field> : null}
          </div>
        </Panel>
        {own ? (
          <Panel title="Script" note="The script gets the data file and an output folder. ReplicaLab computes the metrics from the predictions it writes.">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Repository">{(p) => <Select {...p} value={repo?.id ?? ""} onChange={(e) => setSnapshot(e.target.value)}>{repositories.data?.map((r) => <option key={r.id} value={r.id}>{r.name} {r.commit_sha.slice(0, 7)}</option>)}</Select>}</Field>
              <Field label="Python file">{(p) => <><Input {...p} required list="entrypoints" value={c.entrypoint} onChange={(e) => set("entrypoint", e.target.value)} /><datalist id="entrypoints">{((repo?.inspection as { entrypoints?: string[] } | undefined)?.entrypoints ?? []).map((x) => <option key={x} value={x} />)}</datalist></>}</Field>
              <Field className="sm:col-span-2" label="Arguments" hint="{data} is the data file, {output} the output folder and {seed} the seed of the run.">{(p) => <Input {...p} className="font-mono" value={args} onChange={(e) => setArgs(e.target.value)} placeholder="--data {data} --output {output} --seed {seed}" />}</Field>
            </div>
            <p className="mt-4 text-[0.8125rem] text-mist">Required output: <code className="font-mono text-ink">predictions.csv</code> with the columns <code className="font-mono text-ink">y_true</code> and <code className="font-mono text-ink">y_pred</code>. Columns named <code className="font-mono text-ink">score_&lt;class&gt;</code> allow ROC-AUC.</p>
          </Panel>
        ) : (
          <>
            <Panel title="Data split">
              <div className="grid gap-4 sm:grid-cols-3">
                {Pick("split.method", "Method", ["holdout", "cross_validation", "group", "chronological", "predefined"])}
                {c.split.method === "cross_validation" ? Num("split.folds", "Folds", "1") : c.split.method === "predefined" ? null : Num("split.test_fraction", "Test share")}
                {c.split.method === "holdout" ? Num("split.validation_fraction", "Validation share") : null}
                {c.split.method === "group" ? Column("split.group_column", "Group column") : null}
                {c.split.method === "chronological" ? Column("split.time_column", "Time column") : null}
                {c.split.method === "predefined" ? <>{Column("split.split_column", "Split column")}<Field label="Value for training">{(p) => <Input {...p} value={c.split.train_value} onChange={(e) => set("split.train_value", e.target.value)} />}</Field><Field label="Value for testing">{(p) => <Input {...p} value={c.split.test_value} onChange={(e) => set("split.test_value", e.target.value)} />}</Field></> : null}
              </div>
              {c.task === "classification" && ["holdout", "cross_validation"].includes(c.split.method) ? <div className="mt-4"><Checkbox label="Keep class shares equal (stratified)" hint={origin("split.stratified")} checked={c.split.stratified} onChange={(e) => set("split.stratified", e.target.checked)} /></div> : null}
              <div className="mt-4"><Checkbox label="Use the same split in every run" hint="Only the model seed changes. By default the split changes with the seed." checked={c.split.split_seed !== null} onChange={(e) => set("split.split_seed", e.target.checked ? 0 : null)} /></div>
            </Panel>
            <Panel title="Preprocessing" note="Fitted on training rows only.">
              <div className="grid gap-4 sm:grid-cols-3">{Pick("preprocessing.missing", "Missing values", ["none", "mean", "median", "most_frequent", "zero", "drop"])}{Pick("preprocessing.scaling", "Scaling", ["none", "standard", "minmax", "robust"])}{Pick("preprocessing.encoding", "Categories", ["one-hot", "ordinal", "none"])}</div>
              {risky.length ? <div className="mt-4"><Notice title={risky.length === 1 ? "One column looks risky as an input" : `${risky.length} columns look risky as inputs`} action={<Button small onClick={() => set("drop_columns", [...c.drop_columns, ...risky])}>Leave {risky.length === 1 ? "it" : "them"} out</Button>}>{risky.slice(0, 6).map((x) => `${x} (${leaks.includes(x) ? "predicts the target alone" : "identifies a record"})`).join(", ")}{risky.length > 6 ? ` and ${risky.length - 6} more` : ""}. A model can score well with them without learning anything useful. Keep them only if the paper uses them.</Notice></div> : null}
              <fieldset className="mt-4"><legend className="mb-1.5 text-[0.8125rem] font-medium">Columns to leave out</legend><details open={columns.length <= 20 || undefined}><summary className={cx("link w-max cursor-pointer text-[0.8125rem]", columns.length <= 20 && "sr-only")}>{c.drop_columns.length ? `${c.drop_columns.length} of ${columns.length - 1} left out` : `All ${columns.length - 1} columns are used`}</summary><div className="mt-2 grid max-h-64 grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-x-4 gap-y-2 overflow-y-auto">{columns.filter((x) => x !== c.target).map((x) => <Checkbox key={x} label={x} checked={c.drop_columns.includes(x)} onChange={(e) => set("drop_columns", e.target.checked ? [...c.drop_columns, x] : c.drop_columns.filter((d) => d !== x))} />)}</div></details></fieldset>
            </Panel>
            {c.framework === "sklearn" ? (
              <Panel title="Model">
                <div className="grid gap-4 sm:grid-cols-3">
                  <Field label="Model" hint={origin("model.name")}>{(p) => <Select {...p} value={c.model.name} onChange={(e) => set("model", { name: e.target.value, parameters: e.target.value === base.model.name ? base.model.parameters : {} })}>{Object.keys(options).map((m) => <option key={m} value={m}>{words(m)}</option>)}</Select>}</Field>
                  {Object.entries(options[c.model.name] ?? {}).map(([k, o]) => (
                    <Field key={k} label={<span className="font-mono">{k}</span>} hint={origin(`model.parameters.${k}`)}>{(p) => o.kind === "choice"
                      ? <Select {...p} value={String(c.model.parameters[k] ?? "")} onChange={(e) => setParameter(k, e.target.value)}><option value="">Library default</option>{o.choices?.map((x) => <option key={x}>{x}</option>)}</Select>
                      : o.kind === "layers" ? <Input {...p} defaultValue={((c.model.parameters[k] as number[] | undefined) ?? []).join(", ")} placeholder="100, 50" onBlur={(e) => setParameter(k, e.target.value.trim() ? e.target.value.split(/[,\s]+/).filter(Boolean).map(Number) : null)} />
                      : <Input {...p} type="number" step={o.kind === "int" ? 1 : "any"} min={o.min} max={o.max} placeholder="Library default" value={String(c.model.parameters[k] ?? "")} onChange={(e) => setParameter(k, number(e.target.value))} />}</Field>))}
                </div>
              </Panel>
            ) : (
              <>
                <Panel title="Network" icon={Network} note="These networks work on tables. Images and text need the authors' code.">
                  <fieldset>
                    <legend className="sr-only">Architecture</legend>
                    <div className="grid gap-3 sm:grid-cols-2">{networks.map(([k, label, text]) => (
                      <label key={k} className={cx("tile flex cursor-pointer gap-3 p-3.5 has-focus-visible:outline-2 has-focus-visible:outline-coral", t.architecture === k ? "selected" : "hover:border-line-strong")}>
                        <input type="radio" name="architecture" value={k} checked={t.architecture === k} onChange={() => set("training.architecture", k)} className="mt-0.5 size-4 shrink-0 accent-[var(--coral-fill)]" />
                        <span><span className="block font-medium">{label}</span><span className="block text-xs text-mist">{text}</span></span>
                      </label>))}</div>
                  </fieldset>
                  {origin("training.architecture") ? <p className="mt-2 text-xs text-slate">{origin("training.architecture")}</p> : null}
                  <div className="mt-4 grid gap-4 sm:grid-cols-3">
                    {t.architecture === "mlp" ? <Field label="Hidden layers" hint={origin("training.hidden_layers") ?? "Units per layer, separated by commas"}>{(p) => <Input {...p} value={layers} onChange={(e) => setLayers(e.target.value)} />}</Field> : <>
                      {Num("training.blocks", "Blocks", "1")}{Num("training.width", t.architecture === "transformer" ? "Width of a token" : "Width", "1")}{t.architecture === "transformer" ? Num("training.heads", "Attention heads", "1") : null}{Num("training.feedforward", "Width inside a block", "1")}
                    </>}
                    {Num("training.dropout", "Dropout")}
                  </div>
                  {t.architecture === "transformer" && t.width % t.heads ? <p role="alert" className="mt-3 text-xs text-bad">The width has to be a multiple of the heads.</p> : null}
                </Panel>
                <Panel title="Training">
                  <div className="grid gap-4 sm:grid-cols-3">
                    {Num("training.epochs", "Epochs", "1")}{Num("training.batch_size", "Batch size", "1")}{Num("training.learning_rate", "Learning rate")}{Pick("training.optimizer", "Optimizer", ["adam", "adamw", "sgd", "rmsprop"])}
                    {["sgd", "rmsprop"].includes(t.optimizer) ? Num("training.momentum", "Momentum") : <>{Num("training.beta1", "Beta 1")}{Num("training.beta2", "Beta 2")}</>}
                    {Num("training.weight_decay", "Weight decay")}{c.task === "classification" ? Num("training.label_smoothing", "Label smoothing") : null}
                    <Field label="Learning-rate schedule" hint={origin("training.schedule")}>{(p) => <Select {...p} value={t.schedule} onChange={(e) => { set("training.schedule", e.target.value); if (e.target.value === "warmup" && !t.warmup_steps) set("training.warmup_steps", 100); }}>{schedules.map(([k, label]) => <option key={k} value={k}>{label}</option>)}</Select>}</Field>
                    {t.schedule === "warmup" ? Num("training.warmup_steps", "Warm-up steps", "1") : null}
                    {Num("training.early_stopping_patience", "Early stopping patience", "1")}
                  </div>
                </Panel>
              </>
            )}
          </>
        )}
        <Panel title="Runs and limits">
          <Field label="Seeds" hint={origins.seeds?.note ?? "One run per seed"} error={parsedSeeds ? undefined : "Use whole numbers, for example 0-9 or 1, 7, 42."}>{(p) => <Input {...p} className="font-mono" value={seeds} onChange={(e) => setSeeds(e.target.value)} />}</Field>
          <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">{limit("cpus", "CPU cores")}{limit("memory_mb", "Memory (MB)")}{limit("timeout_seconds", "Seconds per run")}{limit("disk_mb", "Disk (MB)")}</div>
        </Panel>
      </Split>
    </form>
  );
}

function Page() {
  const { id } = useParams<{ id: string }>();
  const from = useSearchParams().get("from");
  const [chosen, setChosen] = useState("");
  const datasets = useApi<S<"DatasetVersionOut">[]>(`/projects/${id}/datasets`);
  const parent = useApi<S<"ExperimentOut">>(from ? `/projects/${id}/experiments/${from}` : null);
  const dataset = useMemo(() => datasets.data?.find((d) => d.id === (chosen || parent.data?.dataset_version_id)) ?? datasets.data?.find((d) => d.target) ?? datasets.data?.[0], [datasets.data, chosen, parent.data]);
  const version = datasets.data && (!from || parent.data) ? dataset?.id : undefined;
  const draft = useQuery({
    queryKey: ["draft", id, version], enabled: Boolean(version), staleTime: Infinity, retry: false,
    queryFn: () => api<S<"DraftOut">>(`/projects/${id}/experiments/draft`, { json: { dataset_version_id: version } }),
  });
  const refusal = draft.error instanceof ApiError && draft.error.status === 409 ? draft.error : null;
  return (
    <>
      <PageHeader title={from ? `New version of experiment #${parent.data?.number ?? ""}` : "Plan an experiment"} note="Filled in from the approved methodology. Every value shows where it comes from."
        actions={(datasets.data?.length ?? 0) > 1 ? <Select aria-label="Dataset" className="!w-auto" value={dataset?.id} onChange={(e) => setChosen(e.target.value)}>{datasets.data!.map((d) => <option key={d.id} value={d.id}>{d.name}, version {d.version}</option>)}</Select> : null} />
      <Load query={datasets}>{(all) => !all.length ? <Empty title="A dataset is missing" action={<LinkButton tone="primary" href={`/app/projects/${id}/datasets`}>Attach the dataset</LinkButton>}>The experiment needs the data the paper used.</Empty>
        : refusal ? <Empty title="The plan cannot be made yet" action={<LinkButton tone="primary" href={`/app/projects/${id}/${refusal.code === "no_target" ? "datasets" : "methodology"}`}>{refusal.code === "no_target" ? "Choose the target" : "Open the methodology"}</LinkButton>}>{refusal.message}</Empty>
        : <Load query={draft} rows={8}>{(d) => dataset ? <Form key={`${dataset.id}${parent.data?.id ?? ""}`} project={id} draft={d} parent={parent.data ?? null} dataset={dataset} /> : null}</Load>}</Load>
    </>
  );
}
export default function NewExperiment() {
  return <Suspense><Page /></Suspense>;
}
