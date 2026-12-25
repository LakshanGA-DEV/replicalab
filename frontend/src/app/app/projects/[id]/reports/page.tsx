"use client";

import { FileText } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";
import { reportFile, ReportTable } from "@/components/report-list";
import { Empty, LinkButton, Load, Notice, PageHeader, Panel } from "@/components/ui";
import type { S } from "@/lib/api";
import { useApi } from "@/lib/hooks";

export default function ReportsPage() {
  const { id } = useParams<{ id: string }>();
  const [open, setOpen] = useState("");
  const query = useApi<S<"ReportOut">[]>(`/projects/${id}/reports`);
  return (
    <>
      <PageHeader title="Reports" note="Reports are made from stored evidence and never change afterwards." actions={<LinkButton href={`/app/projects/${id}/verification`}>Create one from a decision</LinkButton>} />
      <Load query={query}>{(rows) => {
        const r = rows.find((x) => x.id === open) ?? rows[0];
        return r ? (
          <div className="space-y-5">
            <Panel flush><ReportTable rows={rows} open={r.id} onOpen={setOpen} /></Panel>
            {!r.lineage_complete ? <Notice title="The chain of evidence has gaps">The report names what is missing.</Notice> : null}
            <Panel title={`Version ${r.version}`} flush><iframe key={r.id} title={`Report version ${r.version}`} src={reportFile(r, "html", true)} sandbox="" className="h-[80dvh] w-full rounded-b-lg bg-white" /></Panel>
          </div>
        ) : <div className="panel"><Empty icon={FileText} title="No reports yet">Open a decision and create its report.</Empty></div>;
      }}</Load>
    </>
  );
}
