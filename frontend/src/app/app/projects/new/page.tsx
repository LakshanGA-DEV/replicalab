"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Button, Field, Input, LinkButton, PageHeader, Panel, Select, Textarea } from "@/components/ui";
import { api, type S } from "@/lib/api";
import { useMe, useSend } from "@/lib/hooks";

export default function NewProject() {
  const router = useRouter();
  const me = useMe();
  const [form, setForm] = useState({ name: "", domain: "", objective: "", description: "", organization_id: "" });
  const orgs = me.data?.organizations.filter((o) => ["OWNER", "ADMINISTRATOR", "RESEARCHER"].includes(o.role)) ?? [];
  const send = useSend(() => api<S<"ProjectOut">>("/projects", { json: { ...form, organization_id: form.organization_id || null } }), { text: "Project created. Add the paper next.", then: (p) => router.push(`/app/projects/${p.id}/paper`) });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="New project" note="You add the paper, data and code in the next steps." />
      <Panel>
        <form className="space-y-5" onSubmit={(e: FormEvent) => { e.preventDefault(); send.mutate(); }}>
          <Field label="Name">{(p) => <Input {...p} required autoFocus maxLength={160} value={form.name} onChange={set("name")} placeholder="Heart disease prediction with random forests" />}</Field>
          <Field label="Research field" hint="Optional">{(p) => <Input {...p} maxLength={80} value={form.domain} onChange={set("domain")} placeholder="Tabular learning" />}</Field>
          <Field label="What do you want to find out?" hint="Optional. Shown at the top of the project.">{(p) => <Textarea {...p} maxLength={4000} value={form.objective} onChange={set("objective")} />}</Field>
          <Field label="Notes" hint="Optional">{(p) => <Textarea {...p} maxLength={8000} value={form.description} onChange={set("description")} />}</Field>
          {orgs.length > 1 ? <Field label="Organization">{(p) => <Select {...p} value={form.organization_id || orgs[0]!.id} onChange={set("organization_id")}>{orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</Select>}</Field> : null}
          <div className="flex justify-end gap-2 pt-1"><LinkButton href="/app/projects" tone="ghost">Cancel</LinkButton><Button type="submit" tone="primary" busy={send.isPending}>Create project</Button></div>
        </form>
      </Panel>
    </div>
  );
}
