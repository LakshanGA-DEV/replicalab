"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import type { S } from "@/lib/api";
import { ago, between, metric, words } from "@/lib/format";
import { Button, Num, Status, Table } from "./ui";

export function ExperimentTable({ rows, compare, withProject }: { rows: S<"ExperimentCard">[]; compare?: string; withProject?: boolean }) {
  const [picked, setPicked] = useState<string[]>([]);
  const router = useRouter();
  return (
    <>
      {compare && picked.length ? (
        <div className="flex flex-wrap items-center gap-3 border-t border-line bg-raised px-5 py-2.5">
          <span>{picked.length} selected</span>
          <Button small tone="primary" disabled={picked.length < 2} onClick={() => router.push(`/app/projects/${compare}/experiments/compare?ids=${picked.join(",")}`)}>Compare</Button>
          <Button small tone="ghost" onClick={() => setPicked([])}>Clear</Button>
          {picked.length < 2 ? <span className="text-xs text-slate">Choose at least two.</span> : null}
        </div>
      ) : null}
      <Table label="Experiments" head={[...(compare ? [<span key="s" className="sr-only">Select</span>] : []), "Experiment", ...(withProject ? ["Project"] : []), "State", "Runs", { text: "Main metric", right: true }, "Decision", { text: "Duration", right: true }, "Created"]}>
        {rows.map((e) => (
          <tr key={e.id} className="hover:bg-raised/50">
            {compare ? <td><input type="checkbox" className="size-4 accent-[var(--violet-fill)]" aria-label={`Select experiment ${e.number}`} disabled={e.state !== "COMPLETED" || (picked.length >= 6 && !picked.includes(e.id))} checked={picked.includes(e.id)} onChange={(x) => setPicked(x.target.checked ? [...picked, e.id] : picked.filter((p) => p !== e.id))} /></td> : null}
            <td className="min-w-44"><Link className="font-medium hover:underline" href={`/app/projects/${e.project_id}/experiments/${e.id}`}>#{e.number} {e.name}</Link><span className="block text-xs text-slate">{e.framework === "repository" ? e.model : words(e.model)}{e.parent_id && e.change_note ? `. ${e.change_note}` : ""}</span></td>
            {withProject ? <td className="min-w-32"><Link className="hover:underline" href={`/app/projects/${e.project_id}`}>{e.project_name}</Link></td> : null}
            <td><Status plain state={e.state} /></td>
            <td className="tnum whitespace-nowrap">{e.runs_completed} of {e.runs_total}</td>
            <Num>{e.primary_metric ? <><span className="block">{metric(e.primary_value, e.primary_is_fraction)}</span><span className="block font-sans text-xs text-slate">{e.primary_label}</span></> : "—"}</Num>
            <td>{e.outcome ? <Status state={e.outcome} /> : "—"}</td>
            <Num>{e.started_at ? between(e.started_at, e.finished_at) : "—"}</Num>
            <td className="whitespace-nowrap text-mist">{ago(e.created_at)}</td>
          </tr>
        ))}
      </Table>
    </>
  );
}
