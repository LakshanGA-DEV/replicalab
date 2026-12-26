/** The part of the project overview that the API describes only as an object. */
export type Stage = { label: string; state: "done" | "current" | "todo" | "problem"; seconds: number | null; note: string; link: string };
export type SpecField = { key: string; label: string; group: string; value: unknown; state: string; page: number | null; location: string; quote: string };
export type Part = { title: string; page: number; note: string };
export type Board = {
  specification: { id: string; version: number; approved: boolean; fields: SpecField[]; open: number; metrics: string[]; results: number } | null;
  source: { label: string; url: string } | null;
  parts: { tables: Part[]; figures: Part[] };
  dataset: { name: string; version: number; label: string; provider: string; url: string; rows: number; features: number; license: string; digest: string; checks: { label: string; state: string }[] } | null;
  repository: { name: string; url: string; commit: string; branch: string; language: string; files: number; digest: string; added: string; mismatches: number; compared: boolean } | null;
  events: { id: string; summary: string; action: string; actor: string; at: string }[];
};

/** "Section 3.2 Models" and "Table 2: Results" shortened for a tag. */
export function place(page: number | null, location: string): string {
  const table = /^(Table|Figure)\s*([A-Z]?\d+)/i.exec(location);
  const section = /^(\d+(?:\.\d+)*)/.exec(location);
  return [page ? `p. ${page}` : "", table ? `${table[1]} ${table[2]}` : section ? `Sec. ${section[1]}` : ""].filter(Boolean).join(", ") || "By hand";
}
