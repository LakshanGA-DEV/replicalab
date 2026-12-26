export const percent = (v: number, digits = 2) => `${(v * 100).toFixed(digits)}%`;

/** A metric value on its natural scale: shares as percentages, everything else as a number. */
export function metric(value: number | null | undefined, isFraction: boolean): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return isFraction ? percent(value) : compact(value);
}

export function compact(value: number): string {
  if (value === 0) return "0";
  const size = Math.abs(value);
  return size >= 1e5 || size < 1e-3 ? value.toExponential(2) : String(Number(value.toPrecision(4)));
}

/** Reproduced minus published. Shares are given in percentage points, never as "%". */
export function difference(value: number | null | undefined, isFraction: boolean): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const shown = isFraction ? value * 100 : value;
  const text = isFraction ? Math.abs(shown).toFixed(2) : compact(Math.abs(shown));
  const sign = Number(text) === 0 ? "" : shown > 0 ? "+" : "−";
  return `${sign}${text}${isFraction ? " pp" : ""}`;
}

export function pValue(p: number | null | undefined): string {
  if (p === null || p === undefined) return "—";
  return p < 0.001 ? "< 0.001" : p.toFixed(3);
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = n / 1024;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${value >= 100 ? value.toFixed(0) : value.toFixed(1)} ${units[i]}`;
}

export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return "—";
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  return h ? `${h} h ${m} min` : `${m} min ${total % 60} s`;
}

export function between(start?: string | null, end?: string | null): string {
  if (!start) return "—";
  return duration(((end ? Date.parse(end) : Date.now()) - Date.parse(start)) / 1000);
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

export function ago(iso: string, now = Date.now()): string {
  const s = Math.max(0, (now - Date.parse(iso)) / 1000);
  if (s < 60) return "just now";
  for (const [unit, size] of [["minute", 60], ["hour", 3600], ["day", 86400]] as const) {
    const next = { minute: 3600, hour: 86400, day: 86400 * 30 }[unit];
    if (s < next) {
      const n = Math.floor(s / size);
      return `${n} ${unit}${n === 1 ? "" : "s"} ago`;
    }
  }
  return when(iso);
}

export const words = (state: string) => {
  const text = state.replaceAll("_", " ").toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export function value(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (Array.isArray(v)) return v.length ? v.map(value).join(", ") : "none";
  if (typeof v === "number") return Number.isInteger(v) ? v.toLocaleString("en-US") : compact(v);
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

/** Axis ticks at 1, 2 or 5 times a power of ten that cover the data without distorting it. */
export function ticks(low: number, high: number, count = 5): number[] {
  if (!(high > low)) return [low];
  const raw = (high - low) / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let v = Math.ceil(low / step) * step; v <= high + step * 1e-9; v += step) out.push(Number(v.toPrecision(12)));
  return out;
}

const MODELS: Record<string, string> = { mlp: "MLP", cnn: "CNN", rnn: "RNN", svm: "SVM", knn: "k-NN", resnet: "Residual network", transformer: "Transformer", word_embedding: "Word embedding" };
const NETWORKS: Record<string, string> = { mlp: "Fully connected", resnet: "Residual network", transformer: "Attention network", plain: "Deep, without shortcuts" };
export const networkName = (key: string) => NETWORKS[key] ?? words(key);

/** The last part of a setting's path, as words: "training.learning_rate" is "Learning rate". */
export const settingName = (path: string) => words(path.split(".").at(-1) ?? path);
export const modelName = (key: string) => MODELS[key] ?? words(key);

/** The end of an axis from zero that holds a share, with a little room above it. */
export const axisEnd = (top: number) => [0.1, 0.2, 0.4, 0.6, 0.8, 1].find((m) => m >= top * 1.1) ?? 1;
