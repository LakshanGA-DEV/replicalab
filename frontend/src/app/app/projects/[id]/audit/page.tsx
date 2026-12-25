"use client";

import { ShieldCheck } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Button, Code, Digest, Empty, Field, Load, Notice, PageHeader, Panel, Select, Textarea } from "@/components/ui";
import { api, type S } from "@/lib/api";
import { when, words } from "@/lib/format";
import { useApi, useMe, useProject, useSend, type Page } from "@/lib/hooks";

const filters = [["", "Everything"], ["paper", "Papers"], ["methodology", "Methodology"], ["dataset", "Datasets"], ["repository", "Repositories"], ["protocol", "Criteria"], ["experiment", "Experiments"], ["verification", "Verification"], ["report", "Reports"], ["review", "Reviews"], ["member", "Members"], ["invitation", "Invitations"]] as const;

function MyReviews({ id }: { id: string }) {
  const me = useMe();
  const reviews = useApi<S<"ReviewOut">[]>(`/projects/${id}/reviews`);
  const [text, setText] = useState<Record<string, string>>({});
  const decide = useSend(({ review, decision }: { review: string; decision: string }) => api(`/projects/${id}/reviews/${review}`, { json: { decision, feedback: text[review] ?? "" } }), { text: "Review sent." });
  const open = reviews.data?.filter((r) => r.reviewer_id === me.data?.user.id && r.decision === "PENDING") ?? [];
  return open.map((r) => (
    <section key={r.id} className="panel mb-5 border-magenta/50 p-5" aria-label="Review request">
      <h2 className="text-base font-semibold">Your review of the {r.subject_type} is requested</h2>
      <a className="link text-[0.8125rem]" href={r.subject_type === "methodology" ? `/app/projects/${id}/methodology` : `/app/projects/${id}/experiments/${r.subject_id}`}>Open it</a>
      <Field className="mt-3" label="Feedback">{(p) => <Textarea {...p} maxLength={4000} value={text[r.id] ?? ""} onChange={(e) => setText({ ...text, [r.id]: e.target.value })} />}</Field>
      <div className="mt-3 flex flex-wrap justify-end gap-2"><Button busy={decide.isPending} disabled={!text[r.id]?.trim()} onClick={() => decide.mutate({ review: r.id, decision: "CHANGES_REQUESTED" })}>Ask for changes</Button><Button tone="primary" busy={decide.isPending} onClick={() => decide.mutate({ review: r.id, decision: "APPROVED" })}>Approve</Button></div>
    </section>
  ));
}

export default function AuditPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useProject(id);
  const [filter, setFilter] = useState("");
  const [limit, setLimit] = useState(50);
  const query = useApi<Page<S<"AuditEventOut">>>(`/projects/${id}/audit?limit=${limit}&action=${filter}`, { placeholderData: (old) => old });
  const check = useSend(() => api<S<"ChainOut">>(`/projects/${id}/audit/verify`));
  return (
    <>
      <PageHeader title="Audit trail" note="Each entry contains the checksum of the one before it. A later change breaks the chain." actions={<><Select aria-label="Show" className="!w-auto" value={filter} onChange={(e) => { setFilter(e.target.value); setLimit(50); }}>{filters.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select><Button icon={ShieldCheck} busy={check.isPending} onClick={() => check.mutate()}>Check the chain</Button></>} />
      {check.data ? <div className="mb-5">{check.data.intact ? <Notice tone="good" title="The chain is intact">{check.data.events} entries were recalculated.</Notice> : <Notice tone="bad" title="The chain is broken">Entry {check.data.broken_at} does not match its checksum.</Notice>}</div> : null}
      {can("review") ? <MyReviews id={id} /> : null}
      <Load query={query} rows={8}>{(page) => page.items.length ? (
        <Panel flush>
          <ol>{page.items.map((e) => (
            <li key={e.id} className="border-b border-line px-5 py-3 last:border-0">
              <div className="grid gap-x-4 gap-y-0.5 sm:grid-cols-[3rem_minmax(0,1fr)_auto]">
                <span className="tnum font-mono text-xs leading-5 text-slate">{e.sequence}</span>
                <span className="min-w-0"><span className="break-words">{e.summary}</span><span className="block text-xs text-slate">{e.actor_name === "system" ? "ReplicaLab" : e.actor_name}, <span className="font-mono">{e.action}</span></span></span>
                <span className="flex items-baseline gap-3 text-xs whitespace-nowrap text-slate">{when(e.created_at)}<Digest value={e.digest} length={8} /></span>
              </div>
              {Object.keys(e.data).length ? <details className="mt-1 sm:ml-16"><summary className="text-xs text-slate hover:text-ink">Data</summary><div className="mt-2"><Code label={`Data of entry ${e.sequence}`}>{JSON.stringify(e.data, null, 2)}</Code></div></details> : null}
            </li>))}</ol>
          {page.total > page.items.length ? <div className="border-t border-line p-4 text-center"><Button small busy={query.isFetching} onClick={() => setLimit(Math.min(200, limit + 50))} disabled={limit >= 200}>Show more</Button></div> : null}
        </Panel>
      ) : <Empty title={filter ? `Nothing about ${words(filter).toLowerCase()} yet` : "No entries yet"} />}</Load>
    </>
  );
}
