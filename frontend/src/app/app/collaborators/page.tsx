"use client";

import { useState } from "react";
import { AddPerson, Members } from "@/components/members";
import { Button, Field, Input, Load, PageHeader, Panel, Select } from "@/components/ui";
import { api, type S } from "@/lib/api";
import { ago, words } from "@/lib/format";
import { useApi, useMe, useSend } from "@/lib/hooks";

function Organization({ o }: { o: S<"OrganizationOut"> }) {
  const manage = ["OWNER", "ADMINISTRATOR"].includes(o.role);
  const members = useApi<S<"MemberOut">[]>(`/organizations/${o.id}/members`);
  const [form, setForm] = useState({ name: o.name, max_concurrent_runs: String(o.max_concurrent_runs), monthly_cpu_seconds: String(o.monthly_cpu_seconds), monthly_llm_tokens: String(o.monthly_llm_tokens), member_cpu_seconds: String(o.member_cpu_seconds) });
  const save = useSend(() => api(`/organizations/${o.id}`, { method: "PATCH", json: { name: form.name, max_concurrent_runs: Number(form.max_concurrent_runs), monthly_cpu_seconds: Number(form.monthly_cpu_seconds), monthly_llm_tokens: Number(form.monthly_llm_tokens), member_cpu_seconds: Number(form.member_cpu_seconds) } }), { text: "Organization saved." });
  const number = (k: "max_concurrent_runs" | "monthly_cpu_seconds" | "monthly_llm_tokens" | "member_cpu_seconds", label: string) => <Field label={label}>{(p) => <Input {...p} type="number" min={k === "max_concurrent_runs" ? 1 : 0} required disabled={!manage} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />}</Field>;
  return (
    <div className="space-y-5">
      <Panel title="Members" note="Administrators and owners see every project of the organization. Others see only projects they belong to.">
        <Load query={members}>{(list) => <Members list={list} base={`/organizations/${o.id}/members`} role={o.role} manage={manage} />}</Load>
        {manage ? <div className="mt-3 border-t border-line pt-5"><AddPerson path={`/organizations/${o.id}/members`} role={o.role} button="Add" text="Member added." hint="The person needs an account first." /></div> : null}
      </Panel>
      <Panel title="Organization">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <Field label="Name">{(p) => <Input {...p} required maxLength={120} disabled={!manage} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
          <div className="grid gap-4 sm:grid-cols-2">{number("max_concurrent_runs", "Experiments at the same time")}{number("monthly_cpu_seconds", "CPU seconds per month")}{number("member_cpu_seconds", "CPU seconds per person and month (0: no limit)")}{number("monthly_llm_tokens", "Model tokens per month")}</div>
          {manage ? <div className="flex justify-end"><Button type="submit" tone="primary" busy={save.isPending}>Save</Button></div> : null}
        </form>
      </Panel>
    </div>
  );
}

export default function Collaborators() {
  const me = useMe();
  const invitations = useApi<S<"InvitationOut">[]>("/invitations");
  const [org, setOrg] = useState("");
  const answer = useSend(({ id, how }: { id: string; how: "accept" | "decline" }) => api(`/invitations/${id}/${how}`, { method: "POST" }), { text: "Answer saved." });
  const orgs = me.data?.organizations ?? [];
  const o = orgs.find((x) => x.id === org) ?? orgs[0];
  return (
    <div className="max-w-3xl">
      <PageHeader title="Collaborators" note="To share a single project, invite people in its settings." actions={orgs.length > 1 ? <Select aria-label="Organization" className="!w-auto" value={o?.id} onChange={(e) => setOrg(e.target.value)}>{orgs.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select> : null} />
      {invitations.data?.length ? <section className="panel mb-5 border-magenta/50 p-5" aria-labelledby="inv"><h2 id="inv" className="text-base font-semibold">Invitations for you</h2><ul className="mt-2 divide-y divide-line">{invitations.data.map((i) => <li key={i.id} className="flex flex-wrap items-center justify-between gap-3 py-3"><span><span className="font-medium">{i.project_name}</span><span className="block text-xs text-slate">As {words(i.role).toLowerCase()}, {ago(i.created_at)}</span></span><span className="flex gap-2"><Button small tone="ghost" onClick={() => answer.mutate({ id: i.id, how: "decline" })}>Decline</Button><Button small tone="primary" onClick={() => answer.mutate({ id: i.id, how: "accept" })}>Accept</Button></span></li>)}</ul></section> : null}
      {o ? <Organization key={o.id} o={o} /> : null}
    </div>
  );
}
