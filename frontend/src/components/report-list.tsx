import { Download } from "lucide-react";
import Link from "next/link";
import type { S } from "@/lib/api";
import { when } from "@/lib/format";
import { Digest, Status, Table } from "./ui";

const file = (r: S<"ReportOut">, kind: "html" | "pdf", inline = false) => `/api/v1/projects/${r.project_id}/reports/${r.id}/${kind}${inline ? "?inline=1" : ""}`;

export function ReportTable({ rows, withProject, open, onOpen }: { rows: S<"ReportOut">[]; withProject?: boolean; open?: string; onOpen?: (id: string) => void }) {
  return (
    <Table label="Reports" head={["Report", ...(withProject ? ["Project"] : []), "Decision", "Created", "PDF checksum", <span key="d" className="sr-only">Download</span>]}>
      {rows.map((r) => (
        <tr key={r.id} className={open === r.id ? "bg-raised/60" : ""}>
          <td className="font-medium whitespace-nowrap">{onOpen ? <button type="button" className="link" onClick={() => onOpen(r.id)}>Version {r.version}</button> : <Link className="link" href={`/app/projects/${r.project_id}/reports`}>Version {r.version}</Link>}<span className="block text-xs font-normal text-slate">Experiment #{r.experiment_number}</span></td>
          {withProject ? <td><Link className="hover:underline" href={`/app/projects/${r.project_id}`}>{r.project_name}</Link></td> : null}
          <td><Status state={r.outcome} /></td>
          <td className="whitespace-nowrap text-mist">{when(r.created_at)}</td>
          <td><Digest value={r.pdf_digest} /></td>
          <td className="whitespace-nowrap">{(["pdf", "html"] as const).map((k) => <a key={k} className="link mr-3 inline-flex items-center gap-1 font-medium" href={file(r, k)} download><Download size={13} aria-hidden />{k.toUpperCase()}</a>)}</td>
        </tr>
      ))}
    </Table>
  );
}
export { file as reportFile };
