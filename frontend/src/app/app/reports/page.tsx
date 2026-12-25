"use client";

import { FileText } from "lucide-react";
import { ReportTable } from "@/components/report-list";
import { Empty, Load, PageHeader, Panel } from "@/components/ui";
import type { S } from "@/lib/api";
import { useApi, type Page } from "@/lib/hooks";

export default function Reports() {
  const query = useApi<Page<S<"ReportOut">>>("/reports?limit=100");
  return (
    <>
      <PageHeader title="Reports" note="The latest 100 reports of your projects." />
      <Load query={query}>{(page) => <Panel flush>{page.items.length ? <ReportTable rows={page.items} withProject /> : <Empty icon={FileText} title="No reports yet">Create one from a decision inside a project.</Empty>}</Panel>}</Load>
    </>
  );
}
