"use client";

import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import type { S } from "@/lib/api";
import { ago, bytes, words } from "@/lib/format";
import { useApi, type Page } from "@/lib/hooks";
import { Button, Digest, Empty, Load, Num, PageHeader, Panel, Status, Table } from "./ui";

/** Datasets or repositories of every project. */
export function Library({ kind, title, note, icon, warning, empty }: { kind: "datasets" | "repositories"; title: string; note: string; icon: LucideIcon; warning: string; empty: string }) {
  const [limit, setLimit] = useState(50);
  const query = useApi<Page<S<"LibraryItem">>>(`/${kind}?limit=${limit}`, { placeholderData: (old) => old });
  return (
    <>
      <PageHeader title={title} note={note} />
      <Load query={query}>{(page) => (
        <Panel flush>{page.items.length ? (
          <>
            <Table label={title} head={["Name", "Project", "Version", "License", warning, { text: "Size", right: true }, "Checksum", "Added"]}>
              {page.items.map((i) => (
                <tr key={i.id} className="hover:bg-raised/50">
                  <td className="min-w-40"><Link className="font-medium hover:underline" href={`/app/projects/${i.project_id}/${kind === "datasets" ? "datasets" : "repository"}`}>{i.name}</Link><span className="block text-xs text-slate">{i.detail}, {words(i.provider)}</span></td>
                  <td className="min-w-32"><Link className="hover:underline" href={`/app/projects/${i.project_id}`}>{i.project_name}</Link></td>
                  <td className="font-mono text-xs whitespace-nowrap">{i.revision}</td>
                  <td>{i.license || "Not stated"}<br /><Status plain state={i.license_state} /></td>
                  <td>{i.warnings ? <Status plain state="WARNING" label={String(i.warnings)} /> : <Status plain state="CLEAR" label="None" />}</td>
                  <Num>{bytes(i.size)}</Num><td><Digest value={i.digest} length={10} /></td><td className="whitespace-nowrap text-mist">{ago(i.created_at)}</td>
                </tr>))}
            </Table>
            {page.total > page.items.length ? <div className="border-t border-line p-4 text-center"><Button small busy={query.isFetching} disabled={limit >= 200} onClick={() => setLimit(Math.min(200, limit + 50))}>Show more</Button></div> : null}
          </>
        ) : <Empty icon={icon} title={empty}>Material is attached inside a project.</Empty>}</Panel>
      )}</Load>
    </>
  );
}
