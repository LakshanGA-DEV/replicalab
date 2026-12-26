/** The experiment configuration, as the backend validates it. */
export type Config = {
  framework: "sklearn" | "pytorch" | "repository";
  task: "classification" | "regression";
  target: string;
  positive_label: string | null;
  drop_columns: string[];
  separator: string;
  split: { method: string; test_fraction: number; validation_fraction: number; stratified: boolean; split_seed: number | null; folds: number; split_column: string; train_value: string; test_value: string; group_column: string; time_column: string };
  preprocessing: { missing: string; scaling: string; encoding: string };
  model: { name: string; parameters: Record<string, unknown> };
  training: { epochs: number; batch_size: number; learning_rate: number; optimizer: string; weight_decay: number; hidden_layers: number[]; dropout: number; early_stopping_patience: number;
    architecture: "mlp" | "plain" | "resnet" | "transformer"; blocks: number; width: number; feedforward: number; heads: number; momentum: number; beta1: number; beta2: number; label_smoothing: number; schedule: "constant" | "step" | "cosine" | "warmup"; warmup_steps: number };
  seeds: number[];
  entrypoint: string;
  arguments: string[];
};
export type Limits = { cpus: number; memory_mb: number; timeout_seconds: number; disk_mb: number; pids: number; artifact_mb: number; gpus: number; network: "none" };
export const LIMITS: Limits = { cpus: 1, memory_mb: 1024, timeout_seconds: 600, disk_mb: 512, pids: 128, artifact_mb: 100, gpus: 0, network: "none" };
export type Origin = { origin: "PAPER" | "INFERRED" | "USER" | "DEFAULT"; value: unknown; paper_value: unknown; note: string };
export type Estimate = { runs: number; cpu_seconds: number | null; cpu_seconds_range: [number, number] | null; memory_mb: number | null; storage_mb: number | null; note: string };
export type Protocol = {
  metrics: { metric: string; published_metric: string; published_value: number; tolerance: number; tolerance_kind: "absolute" | "relative"; mode: "two_sided" | "non_inferior"; required: boolean }[];
  required_runs: number; conditions: string[]; confidence_level: number; alpha: number; equivalence_required: boolean; correction: string; notes: string;
};

/** "0, 1, 5-8" as a list of numbers. Returns null when a part is not a whole number. */
export function parseSeeds(text: string): number[] | null {
  const out: number[] = [];
  for (const part of text.split(/[\s,]+/).filter(Boolean)) {
    const range = /^(\d+)-(\d+)$/.exec(part);
    if (range) {
      const [a, b] = [Number(range[1]), Number(range[2])];
      if (b < a || b - a >= 50) return null;
      for (let v = a; v <= b; v += 1) out.push(v);
    } else if (/^\d+$/.test(part)) out.push(Number(part));
    else return null;
  }
  return out.length ? [...new Set(out)] : null;
}

/** Shell-like splitting of arguments: spaces separate, quotes group. */
export function parseArguments(text: string): string[] {
  return [...text.matchAll(/"([^"]*)"|'([^']*)'|(\S+)/g)].map((m) => m[1] ?? m[2] ?? m[3] ?? "");
}
export const joinArguments = (args: string[]) => args.map((a) => (/\s/.test(a) || a === "" ? `"${a}"` : a)).join(" ");
