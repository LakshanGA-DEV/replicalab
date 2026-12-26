"use client";

import { Download, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { AddPerson, Members } from "@/components/members";
import { Button, Dialog, Field, Input, Load, Notice, PageHeader, Panel, Textarea } from "@/components/ui";
import { api, type S } from "@/lib/api";
import { words } from "@/lib/format";
import { useApi, useProject, useSend } from "@/lib/hooks";

function General({ p }: { p: S<"ProjectOut"> }) {
  const [form, setForm] = useState({ name: p.name, domain: p.domain, objective: p.objective, description: p.description, approval_cpu_seconds: String(p.approval_cpu_seconds), monthly_cpu_seconds: p.monthly_cpu_seconds === null ? "" : String(p.monthly_cpu_seconds) });
  const save = useSend(() => api(`/projects/${p.id}`, { method: "PATCH", json: { ...form, approval_cpu_seconds: Number(form.approval_cpu_seconds), monthly_cpu_seconds: form.monthly_cpu_seconds ? Number(form.monthly_cpu_seconds) : null } }), { text: "Settings saved." });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Name">{(x) => <Input {...x} required maxLength={160} value={form.name} onChange={set("name")} />}</Field><Field label="Research field">{(x) => <Input {...x} maxLength={80} value={form.domain} onChange={set("domain")} />}</Field></div>
      <Field label="Objective">{(x) => <Textarea {...x} value={form.objective} onChange={set("objective")} />}</Field>
      <Field label="Notes">{(x) => <Textarea {...x} value={form.description} onChange={set("description")} />}</Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Ask again above (CPU seconds)" hint="Experiments that may use more need a separate confirmation.">{(x) => <Input {...x} type="number" min={0} required value={form.approval_cpu_seconds} onChange={set("approval_cpu_seconds")} />}</Field>
        <Field label="Monthly limit (CPU seconds)" hint="Empty: only the limit of the organization applies.">{(x) => <Input {...x} type="number" min={0} value={form.monthly_cpu_seconds} onChange={set("monthly_cpu_seconds")} />}</Field>
      </div>
      <div className="flex justify-end"><Button type="submit" tone="primary" busy={save.isPending}>Save</Button></div>
    </form>
  );
}

export default function SettingsPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const project = useProject(id);
  const manage = project.can("manage");
  const members = useApi<S<"MemberOut">[]>(`/projects/${id}/members`);
  const invited = useApi<S<"InvitationOut">[]>(manage ? `/projects/${id}/invitations` : null);
  const [deleting, setDeleting] = useState(false);
  const [name, setName] = useState("");
  const withdraw = useSend((i: string) => api(`/projects/${id}/invitations/${i}`, { method: "DELETE" }), { text: "Invitation withdrawn." });
  const remove = useSend(() => api(`/projects/${id}?confirm=${encodeURIComponent(name)}`, { method: "DELETE" }), { text: "Project deleted.", then: () => router.push("/app/projects") });
  const p = project.data!;
  return (
    <div className="max-w-3xl space-y-5">
      <PageHeader title="Settings" />
      {manage ? <Panel title="General"><General key={p.id} p={p} /></Panel> : <Notice tone="idle">Only administrators and owners can change the settings.</Notice>}
      <Panel id="people" title="People" note="Administrators and owners of the organization can see the project as well.">
        <Load query={members}>{(list) => <Members list={list} base={`/projects/${id}/members`} role={p.role} manage={manage} />}</Load>
        {invited.data?.length ? <ul className="border-t border-line">{invited.data.map((i) => <li key={i.id} className="flex flex-wrap items-center justify-between gap-3 py-3"><span>{i.email}<span className="block text-xs text-slate">Invited as {words(i.role).toLowerCase()}</span></span><Button small tone="ghost" onClick={() => withdraw.mutate(i.id)}>Withdraw</Button></li>)}</ul> : null}
        {manage ? <div className="mt-3 border-t border-line pt-5"><AddPerson path={`/projects/${id}/invitations`} role={p.role} button="Invite" text="Invitation saved." hint="They see the invitation in ReplicaLab when they sign in with this email. No mail is sent." /></div> : null}
      </Panel>
      <Panel title="Export" note="All records as JSON, with a manifest for every decision. Files are named by their checksum."><a className="inline-flex h-10 items-center gap-2 rounded-md border border-line-strong bg-raised px-4 font-medium hover:border-coral" href={`/api/v1/projects/${id}/export`} download><Download size={16} aria-hidden />Download the project</a></Panel>
      {project.can("delete") ? <Panel title="Delete the project" note="It disappears at once. The operator erases the data after the retention period."><Button tone="danger" icon={Trash2} onClick={() => setDeleting(true)}>Delete</Button></Panel> : null}
      <Dialog open={deleting} onClose={() => setDeleting(false)} title="Delete this project?" footer={<><Button tone="ghost" onClick={() => setDeleting(false)}>Keep it</Button><Button tone="danger" disabled={name !== p.name} busy={remove.isPending} onClick={() => remove.mutate()}>Delete the project</Button></>}>
        <Field label={<>Type <b>{p.name}</b> to confirm</>}>{(x) => <Input {...x} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />}</Field>
      </Dialog>
    </div>
  );
}
