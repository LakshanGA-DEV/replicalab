"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { compact, difference, metric, percent, ticks } from "@/lib/format";
import { cx, Table } from "./ui";

/** Published is coral and reproduced is turquoise everywhere. The theme sets the exact tone. */
export const PUBLISHED = "var(--coral)";
export const REPRODUCED = "var(--teal)";
export const SERIES = ["var(--teal)", "var(--coral)", "var(--amber)", "var(--sky)"] as const;
const INK = "var(--ink)";
const SOFT = "var(--mist)";
const GRID = "var(--grid)";
const BAND = "var(--band)";

export type Comparison = {
  metric: string; label: string; is_fraction: boolean; required: boolean; published: number; reproduced?: number; state: string; reason: string;
  margin: number | null; mode: string; tolerance: number; tolerance_kind: string; difference: number | null; relative_difference_percent: number | null;
  runs: { seed: number; value: number | null; note: string }[];
  summary: { n: number; mean: number; std: number | null; min: number; max: number; ci: [number, number] | null; confidence: number } | null;
  published_model?: string; published_dataset?: string; published_spread: number | null; published_spread_kind: string; published_evidence: { page: number | null; location: string; quote: string } | null;
  difference_test: { ok: boolean; test: string; p_value: number | null; p_adjusted?: number | null; correction?: string; assumptions: string[] } | null;
  equivalence: { ok: boolean; p_value: number | null; equivalent: boolean | null } | null;
  non_inferiority: { ok: boolean; p_value: number | null; non_inferior?: boolean | null } | null;
  effect_size: number | null; sensitivity: { ok: boolean; power: number; runs_for_80_percent: number | null } | null;
};

/** Charts are drawn at their real width, so labels keep their size on a phone. */
function useWidth(max = 768) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    if (!ref.current) return;
    const watch = new ResizeObserver(([entry]) => { if (entry && entry.contentRect.width > 0) setWidth(Math.min(max, Math.round(entry.contentRect.width))); });
    watch.observe(ref.current);
    return () => watch.disconnect();
  }, [max]);
  return [ref, width] as const;
}

/** A chart with its legend and the same data as a table. */
export function Figure({ title, note, legend, table, children, className }:
  { title: ReactNode; note?: ReactNode; legend?: ReactNode; table?: ReactNode; children: ReactNode; className?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <figure className={cx("min-w-0", className)}>
      <figcaption className="mb-2 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <span className="text-sm font-semibold">{title}{note ? <span className="ml-2 text-xs font-normal text-slate">{note}</span> : null}</span>
        {table ? <button type="button" className="link text-xs font-medium" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Show the chart" : "Show as a table"}</button> : null}
      </figcaption>
      {open && table ? <div className="rounded-md border border-line">{table}</div> : (
        <div className="plot tile p-4">
          {legend ? <div className="mb-3 flex flex-wrap gap-x-5 gap-y-1 text-xs" style={{ color: SOFT }}>{legend}</div> : null}
          {children}
        </div>
      )}
    </figure>
  );
}

export function Key({ shape, color, children }: { shape: "bar" | "dot" | "band" | "line" | "dash"; color?: string; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <svg width="16" height="12" aria-hidden>
        {shape === "bar" ? <rect x="7" y="0" width="2.5" height="12" fill={color} /> : null}
        {shape === "dot" ? <circle cx="8" cy="6" r="4.5" fill={color} /> : null}
        {shape === "band" ? <rect y="1" width="16" height="10" rx="2" fill={BAND} /> : null}
        {shape === "line" || shape === "dash" ? <line x1="0" x2="16" y1="6" y2="6" stroke={color} strokeWidth="2.5" strokeDasharray={shape === "dash" ? "4 3" : undefined} /> : null}
      </svg>
      {children}
    </span>
  );
}

/** Published value, tolerance band, single runs, mean and confidence interval on one scale per metric. */
export function MetricComparison({ rows, detail }: { rows: Comparison[]; detail?: boolean }) {
  return (
    <Figure title="Published and reproduced results"
      legend={<><Key shape="bar" color={PUBLISHED}>Published</Key><Key shape="dot" color={REPRODUCED}>Reproduced mean, with confidence interval</Key>{detail ? <Key shape="dot" color="var(--dot)">Single run</Key> : null}<Key shape="band">Tolerance</Key></>}
      table={
        <Table label="Published and reproduced results" head={["Metric", { text: "Published", right: true }, { text: "Reproduced", right: true }, { text: "Difference", right: true }, { text: "Runs", right: true }]}>
          {rows.map((r) => (
            <tr key={r.metric}><td>{r.label}</td>{[metric(r.published, r.is_fraction), metric(r.summary?.mean, r.is_fraction), difference(r.difference, r.is_fraction), r.summary?.n ?? 0].map((v, i) => <td key={i} className="tnum text-right font-mono">{v}</td>)}</tr>
          ))}
        </Table>
      }>
      <div className="space-y-5">{rows.map((r) => <MetricRow key={r.metric} r={r} detail={detail} />)}</div>
    </Figure>
  );
}

function MetricRow({ r, detail }: { r: Comparison; detail?: boolean }) {
  const [box, W] = useWidth();
  const values = r.runs.map((x) => x.value).filter((v): v is number => v !== null);
  const margin = r.margin ?? (r.tolerance_kind === "relative" ? Math.abs(r.published) * r.tolerance : r.tolerance);
  const bandHigh = r.mode === "two_sided" ? r.published + margin : Number.POSITIVE_INFINITY;
  const all = [r.published - margin, r.published + margin, ...(r.summary?.ci ?? []), ...(detail ? values : []), ...(r.summary ? [r.summary.mean] : [])];
  const span = Math.max(...all) - Math.min(...all) || 1;
  const low = Math.min(...all) - span * 0.08;
  const high = Math.max(...all) + span * 0.08;
  const x = (v: number) => ((Math.min(high, Math.max(low, v)) - low) / (high - low)) * (W - 16) + 8;
  const y = detail ? 34 : 14;
  const H = detail ? 66 : 42;
  const text = `${r.label}: published ${metric(r.published, r.is_fraction)}, reproduced ${r.summary ? metric(r.summary.mean, r.is_fraction) : "not measured"}`;
  return (
    <div ref={box} className="mx-auto max-w-3xl">
      <div className="mb-1 flex flex-wrap items-baseline justify-between gap-x-4 text-[0.8125rem]">
        <span className="font-semibold">{r.label}{r.required ? "" : <span className="ml-1.5 font-normal" style={{ color: SOFT }}>optional</span>}</span>
        <span className="tnum" style={{ color: SOFT }}>
          <span style={{ color: "var(--coral)" }}>{metric(r.published, r.is_fraction)}</span>{" → "}
          <span className="font-semibold" style={{ color: REPRODUCED }}>{r.summary ? metric(r.summary.mean, r.is_fraction) : "not measured"}</span>
          {r.difference !== null && r.difference !== undefined ? <span className="ml-2">{difference(r.difference, r.is_fraction)}</span> : null}
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={text} width={W} height={H} className="block max-w-full">
        <title>{text}</title>
        <rect x={x(r.published - margin)} width={Math.max(2, x(Math.min(bandHigh, high)) - x(r.published - margin))} y="2" height={y + 10} rx="3" fill={BAND} />
        <line x1="8" x2={W - 8} y1={y} y2={y} stroke="var(--axis)" />
        {detail ? values.map((v, i) => <circle key={i} cx={x(v)} cy={12 + ((i * 7) % 13)} r="4" fill="var(--dot)" stroke="var(--surface)" strokeWidth="1"><title>{`Seed ${r.runs.filter((q) => q.value !== null)[i]?.seed}: ${metric(v, r.is_fraction)}`}</title></circle>) : null}
        <rect x={x(r.published) - 1.5} y="0" width="3" height={y + 14} fill={PUBLISHED}><title>{`Published ${metric(r.published, r.is_fraction)}`}</title></rect>
        {r.summary?.ci ? <g stroke={REPRODUCED} strokeWidth="2"><line x1={x(r.summary.ci[0])} x2={x(r.summary.ci[1])} y1={y} y2={y} /><line x1={x(r.summary.ci[0])} x2={x(r.summary.ci[0])} y1={y - 5} y2={y + 5} /><line x1={x(r.summary.ci[1])} x2={x(r.summary.ci[1])} y1={y - 5} y2={y + 5} /></g> : null}
        {r.summary ? <circle cx={x(r.summary.mean)} cy={y} r="6.5" fill={REPRODUCED} stroke="var(--surface)" strokeWidth="2"><title>{`Mean of ${r.summary.n} runs: ${metric(r.summary.mean, r.is_fraction)}`}</title></circle> : null}
        {ticks(low, high, W < 420 ? 3 : 5).filter((t) => x(t) > 20 && x(t) < W - 20).map((t) => <text key={t} x={x(t)} y={H - 1} textAnchor="middle" fontSize="12" fill={SOFT}>{r.is_fraction ? percent(t, tickDigits(high - low)) : compact(t)}</text>)}
      </svg>
    </div>
  );
}
const tickDigits = (span: number) => (span > 0.06 ? 0 : span > 0.006 ? 1 : 2);

/** One row per experiment: single runs as dots, the mean as a bar. */
export function RunSpread({ title, groups, isFraction }: { title: string; groups: { name: string; values: { seed: string; value: number }[]; mean: number }[]; isFraction: boolean }) {
  const [box, W] = useWidth();
  const all = groups.flatMap((g) => g.values.map((v) => v.value));
  if (!all.length) return null;
  const pad = (Math.max(...all) - Math.min(...all) || Math.abs(all[0]!) * 0.1 || 1) * 0.12;
  const [low, high] = [Math.min(...all) - pad, Math.max(...all) + pad];
  const [row, left] = [44, 48];
  const x = (v: number) => left + ((v - low) / (high - low)) * (W - left - 12);
  const H = groups.length * row + 24;
  return (
    <Figure title={title} legend={<><Key shape="dot" color="var(--dot)">Single run</Key><Key shape="bar" color={REPRODUCED}>Mean</Key></>}
      table={<Table label={title} head={["Experiment", { text: "Mean", right: true }, "Runs (seed: value)"]}>{groups.map((g) => <tr key={g.name}><td>{g.name}</td><td className="tnum text-right font-mono">{metric(g.mean, isFraction)}</td><td className="tnum font-mono text-xs">{g.values.map((v) => `${v.seed}: ${metric(v.value, isFraction)}`).join(", ")}</td></tr>)}</Table>}>
      <div ref={box}><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title} width={W} height={H} className="mx-auto block max-w-full">
        {ticks(low, high, W < 420 ? 3 : 5).map((t) => <g key={t}><line x1={x(t)} x2={x(t)} y1="0" y2={H - 20} stroke={GRID} /><text x={x(t)} y={H - 4} fontSize="12" textAnchor="middle" fill={SOFT}>{isFraction ? percent(t, tickDigits(high - low)) : compact(t)}</text></g>)}
        {groups.map((g, i) => {
          const y = i * row + row / 2;
          return (
            <g key={g.name}>
              <text x="2" y={y + 4} fontSize="13" fontWeight="600" fill={INK}>{g.name}</text>
              {g.values.map((v, k) => <circle key={v.seed} cx={x(v.value)} cy={y - 8 + ((k * 7) % 17)} r="4.5" fill="var(--dot)" stroke="var(--surface)"><title>{`Seed ${v.seed}: ${metric(v.value, isFraction)}`}</title></circle>)}
              <rect x={x(g.mean) - 1.5} y={y - 15} width="3" height="30" fill={REPRODUCED}><title>{`Mean ${metric(g.mean, isFraction)}`}</title></rect>
            </g>
          );
        })}
      </svg></div>
    </Figure>
  );
}

type Series = { key: string; name: string; color?: string; dashed?: boolean };

/** Lines on a shared x axis, with a crosshair and a tooltip. */
export function Lines({ title, note, data, series, x, xLabel, yLabel, diagonal, base, domain, height = 260, format = compact }:
  { title: string; note?: string; data: Record<string, number | null>[]; series: Series[]; x: string; xLabel: string; yLabel: string; diagonal?: boolean; base?: number; domain?: [number, number]; height?: number; format?: (v: number) => string }) {
  const id = useId();
  const sample = data.length > 40 ? data.filter((_, i) => i % Math.ceil(data.length / 40) === 0) : data;
  return (
    <Figure title={title} note={note}
      legend={series.length > 1 || diagonal || base !== undefined ? <>{series.map((s, i) => <Key key={s.key} shape={s.dashed ? "dash" : "line"} color={s.color ?? SERIES[i % SERIES.length]}>{s.name}</Key>)}{diagonal ? <Key shape="dash" color="var(--slate)">Chance</Key> : null}{base !== undefined ? <Key shape="dash" color="var(--slate)">Share of positives</Key> : null}</> : undefined}
      table={<Table dense label={title} head={[xLabel, ...series.map((s) => ({ text: s.name, right: true }))]}>{sample.map((d, i) => <tr key={`${id}${i}`}><td className="tnum font-mono">{format(d[x] ?? 0)}</td>{series.map((s) => <td key={s.key} className="tnum text-right font-mono">{d[s.key] === null || d[s.key] === undefined ? "—" : format(d[s.key]!)}</td>)}</tr>)}</Table>}>
      <div role="img" aria-label={`${title}. ${yLabel} against ${xLabel}.`} style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 6, right: 14, bottom: 20, left: 4 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey={x} type="number" domain={domain ?? ["dataMin", "dataMax"]} tick={{ fontSize: 11, fill: SOFT }} stroke="var(--axis)" tickFormatter={compact} label={{ value: xLabel, position: "insideBottom", offset: -12, fontSize: 11.5, fill: SOFT }} />
            <YAxis domain={domain ?? ["auto", "auto"]} tick={{ fontSize: 11, fill: SOFT }} stroke="var(--axis)" width={52} tickFormatter={compact} label={{ value: yLabel, angle: -90, position: "insideLeft", offset: 6, fontSize: 11.5, fill: SOFT, style: { textAnchor: "middle" } }} />
            <Tooltip isAnimationActive={false} cursor={{ stroke: "var(--slate)" }} labelFormatter={(v) => `${xLabel} ${format(Number(v))}`} formatter={(v, name) => [format(Number(v)), name]} contentStyle={{ borderRadius: 8, border: "1px solid var(--line-strong)", fontSize: 12, color: INK, background: "var(--raised)" }} />
            {diagonal ? <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--slate)" strokeDasharray="5 4" /> : null}
            {base !== undefined ? <ReferenceLine y={base} stroke="var(--slate)" strokeDasharray="5 4" /> : null}
            {series.map((s, i) => <Line key={s.key} dataKey={s.key} name={s.name} stroke={s.color ?? SERIES[i % SERIES.length]} strokeWidth={2} strokeDasharray={s.dashed ? "6 4" : undefined} dot={data.length === 1} activeDot={{ r: 4 }} isAnimationActive={false} connectNulls />)}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </Figure>
  );
}

export function ConfusionMatrix({ labels, counts }: { labels: string[]; counts: number[][] }) {
  const max = Math.max(1, ...counts.flat());
  return (
    <Figure title="Confusion matrix" note="Counts on the test set">
      <div className="overflow-x-auto">
        <table className="tnum mx-auto border-separate border-spacing-0.5 text-sm">
          <caption className="caption-bottom pt-2 text-xs" style={{ color: SOFT }}>Rows: true class. Columns: predicted class.</caption>
          <thead><tr><td />{labels.map((l) => <th key={l} scope="col" className="px-2 pb-1 text-xs font-medium" style={{ color: SOFT }}>{l}</th>)}</tr></thead>
          <tbody>{counts.map((row, i) => (
            <tr key={labels[i]}>
              <th scope="row" className="pr-2 text-right text-xs font-medium" style={{ color: SOFT }}>{labels[i]}</th>
              {row.map((n, j) => {
                const share = n / max;
                return <td key={j} className={cx("rounded text-center font-semibold", labels.length > 6 ? "h-9 min-w-10 px-1" : "h-16 min-w-20")} style={{ background: `color-mix(in oklab, var(--teal) ${Math.round(share * 34) + (n ? 6 : 0)}%, var(--surface))`, color: INK }}>{n}</td>;
              })}
            </tr>))}</tbody>
        </table>
      </div>
    </Figure>
  );
}

/** Predicted against true values for regression. */
export function Scatter({ points }: { points: [number, number][] }) {
  const all = points.flat();
  const [low, high] = [Math.min(...all), Math.max(...all)];
  const s = (v: number) => 40 + ((v - low) / (high - low || 1)) * 290;
  return (
    <Figure title="Predicted and true values" note={`${points.length} test rows`} legend={<><Key shape="dot" color={REPRODUCED}>Test row</Key><Key shape="dash" color="var(--slate)">Perfect prediction</Key></>}>
      <svg viewBox="0 0 350 350" role="img" aria-label="Predicted against true values" className="mx-auto block h-auto w-full max-w-md">
        {ticks(low, high, 4).map((t) => <g key={t} fontSize="11" fill={SOFT}><line x1={s(t)} x2={s(t)} y1="10" y2="310" stroke={GRID} /><line x1="40" x2="340" y1={350 - s(t)} y2={350 - s(t)} stroke={GRID} /><text x={s(t)} y="324" textAnchor="middle">{compact(t)}</text><text x="35" y={354 - s(t)} textAnchor="end">{compact(t)}</text></g>)}
        <line x1={s(low)} y1={350 - s(low)} x2={s(high)} y2={350 - s(high)} stroke="var(--slate)" strokeDasharray="5 4" />
        {points.map(([a, b], i) => <circle key={i} cx={s(a)} cy={350 - s(b)} r="3.5" fill={REPRODUCED} fillOpacity="0.55" />)}
        <text x="190" y="343" textAnchor="middle" fontSize="12" fill={SOFT}>True value</text>
        <text transform="translate(9 170) rotate(-90)" textAnchor="middle" fontSize="12" fill={SOFT}>Predicted value</text>
      </svg>
    </Figure>
  );
}

export function Histogram({ counts, edges, name }: { counts: number[]; edges: number[]; name: string }) {
  const max = Math.max(1, ...counts);
  return (
    <svg viewBox={`0 0 ${counts.length * 6} 28`} preserveAspectRatio="none" role="img" aria-label={`Distribution of ${name} from ${compact(edges[0] ?? 0)} to ${compact(edges.at(-1) ?? 0)}`} className="h-7 w-28">
      {counts.map((n, i) => <rect key={i} x={i * 6} width="5" y={28 - (n / max) * 28} height={(n / max) * 28} fill="var(--teal)"><title>{`${compact(edges[i] ?? 0)} to ${compact(edges[i + 1] ?? 0)}: ${n}`}</title></rect>)}
    </svg>
  );
}

/** Horizontal bars for shares or scores between zero and one. */
export function Bars({ title, note, rows, format = percent }: { title: string; note?: string; rows: { label: string; value: number; hint?: string }[]; format?: (n: number) => string }) {
  return (
    <Figure title={title} note={note}>
      <dl className="space-y-2.5 text-[0.8125rem]">
        {rows.map((r) => (
          <div key={r.label} className="grid grid-cols-[minmax(3rem,32%)_1fr_4rem] sm:grid-cols-[11rem_1fr_4.5rem] items-center gap-3">
            <dt className="truncate" title={r.label}>{r.label}</dt>
            <dd className="h-3 rounded-r" style={{ background: "var(--raised)" }}><div className="h-full rounded-r" style={{ width: `${Math.max(0, Math.min(1, r.value)) * 100}%`, background: REPRODUCED }} title={r.hint} /></dd>
            <dd className="tnum text-right font-medium">{format(r.value)}</dd>
          </div>
        ))}
      </dl>
    </Figure>
  );
}
