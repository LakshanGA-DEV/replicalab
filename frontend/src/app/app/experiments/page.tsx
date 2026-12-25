"use client";

import { FlaskConical } from "lucide-react";
import { useState } from "react";
import { ExperimentTable } from "@/components/experiment-list";
import { Button, Empty, Load, PageHeader, Panel, Select } from "@/components/ui";
import type { S } from "@/lib/api";
import { words } from "@/lib/format";
import { useApi, type Page } from "@/lib/hooks";

const states = ["APPROVAL_REQUIRED", "QUEUED", "RUNNING", "COMPLETED", "FAILED", "BLOCKED", "CANCELLED", "TIMED_OUT"];

export default function Experiments() {
  const [state, setState] = useState("");
  const [limit, setLimit] = useState(50);
  const query = useApi<Page<S<"ExperimentCard">>>(`/experiments?limit=${limit}&state=${state}`, { placeholderData: (old) => old, refetchInterval: 5000 });
  return (
    <>
      <PageHeader title="Experiments" note="The history over all your projects." actions={<Select aria-label="State" className="!w-auto" value={state} onChange={(e) => { setState(e.target.value); setLimit(50); }}><option value="">Every state</option>{states.map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select>} />
      <Load query={query} rows={8}>{(page) => <Panel flush>{page.items.length ? <><ExperimentTable rows={page.items} withProject />{page.total > page.items.length ? <div className="border-t border-line p-4 text-center"><Button small busy={query.isFetching} disabled={limit >= 200} onClick={() => setLimit(Math.min(200, limit + 50))}>Show more</Button></div> : null}</> : <Empty icon={FlaskConical} title={state ? "No experiment in this state" : "No experiments yet"}>Experiments are planned inside a project.</Empty>}</Panel>}</Load>
    </>
  );
}
