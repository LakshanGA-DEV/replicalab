/** Published results: finding a row among hundreds and choosing what to reproduce. */
export type Row = { id: string; metric: string; model: string; dataset: string; split: string; is_primary: boolean; evidence: { location: string } | null };

/** Every word has to occur somewhere in the row, in any order and any case. */
export function search<T extends Row>(rows: T[], query: string, metric: string, name: (key: string) => string): T[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return rows.filter((r) => {
    if (metric && r.metric !== metric) return false;
    const text = [r.model, r.dataset, r.split, name(r.metric), r.metric, r.evidence?.location ?? ""].join(" ").toLowerCase();
    return words.every((w) => text.includes(w));
  });
}

/** A plan compares each metric with one published value, so a new target replaces the old one. */
export function toggleTarget(rows: Pick<Row, "id" | "metric">[], chosen: string[], id: string): string[] {
  if (chosen.includes(id)) return chosen.filter((x) => x !== id);
  const metric = rows.find((r) => r.id === id)?.metric;
  const same = new Set(rows.filter((r) => r.metric === metric).map((r) => r.id));
  return [...chosen.filter((x) => !same.has(x)), id];
}

export const sameTargets = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

/** Metrics whose averaging the paper does not state. They are not in the catalogue, which lists exact definitions. */
export const UNCLEAR: Record<string, string> = { f1: "F1, averaging not stated", precision: "Precision, averaging not stated", recall: "Recall, averaging not stated" };
