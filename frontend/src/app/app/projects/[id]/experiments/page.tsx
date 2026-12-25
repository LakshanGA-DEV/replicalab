"use client";

import { FlaskConical, Plus } from "lucide-react";
import { useParams } from "next/navigation";
import { ExperimentTable } from "@/components/experiment-list";
import { Empty, isRunning, LinkButton, Load, PageHeader, Panel } from "@/components/ui";
import type { S } from "@/lib/api";
import { useApi, useProject } from "@/lib/hooks";

export default function ExperimentsPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useProject(id);
  const query = useApi<S<"ExperimentCard">[]>(`/projects/${id}/experiments`, { refetchInterval: (q) => (q.state.data?.some((e) => isRunning(e.state)) ? 2000 : 10_000) });
  const add = can("edit") ? <LinkButton tone="primary" icon={Plus} href={`/app/projects/${id}/experiments/new`}>Plan an experiment</LinkButton> : null;
  return (
    <>
      <PageHeader title="Experiments" note="Every change makes a new experiment. Earlier ones stay as they were." actions={add} />
      <Load query={query}>{(rows) => <Panel flush>{rows.length ? <ExperimentTable rows={rows} compare={id} /> : <Empty icon={FlaskConical} title="No experiments yet" action={add}>The plan is filled in from the approved methodology. You decide what runs.</Empty>}</Panel>}</Load>
    </>
  );
}
