"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";
import { setTheme } from "@/components/providers";
import { Button, Dialog, Field, Input, Load, Notice, PageHeader, Panel, Select } from "@/components/ui";
import { api, message, type S } from "@/lib/api";
import { useMe, useSend } from "@/lib/hooks";

function Profile({ user }: { user: S<"UserOut"> }) {
  const [name, setName] = useState(user.name);
  const save = useSend((body: S<"ProfileIn">) => api("/me", { method: "PATCH", json: body }), { text: "Saved." });
  return (
    <Panel title="Profile">
      <form className="grid items-end gap-4 sm:grid-cols-[1fr_1fr_auto]" onSubmit={(e) => { e.preventDefault(); save.mutate({ name }); }}>
        <Field label="Name">{(p) => <Input {...p} required maxLength={120} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Email">{(p) => <Input {...p} disabled value={user.email} />}</Field>
        <Button type="submit" busy={save.isPending}>Save</Button>
      </form>
      <Field className="mt-5 max-w-60" label="Theme" hint="Charts are always drawn on white.">{(p) => <Select {...p} value={user.theme} onChange={(e) => { const theme = e.target.value as "dark" | "light"; setTheme(theme); save.mutate({ theme }); }}><option value="dark">Dark</option><option value="light">Light</option></Select>}</Field>
    </Panel>
  );
}

export default function Account() {
  const me = useMe();
  const [form, setForm] = useState({ current_password: "", new_password: "" });
  const [leaving, setLeaving] = useState(false);
  const [password, setPassword] = useState("");
  const change = useSend(() => api("/me/password", { json: form }), { text: "Password changed. Other sessions were signed out.", quiet: true, then: () => setForm({ current_password: "", new_password: "" }) });
  const remove = useSend(() => api("/me", { method: "DELETE", json: { email: me.data!.user.email, password } }), { quiet: true, then: () => { location.replace("/"); } });
  return (
    <div className="max-w-3xl space-y-5">
      <PageHeader title="Settings" />
      <Load query={me}>{(m) => <Profile user={m.user} />}</Load>
      <Panel title="Password">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); change.mutate(); }}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Current password">{(p) => <Input {...p} type="password" required autoComplete="current-password" value={form.current_password} onChange={(e) => setForm({ ...form, current_password: e.target.value })} />}</Field>
            <Field label="New password" hint="At least 10 characters">{(p) => <Input {...p} type="password" required minLength={10} maxLength={200} autoComplete="new-password" value={form.new_password} onChange={(e) => setForm({ ...form, new_password: e.target.value })} />}</Field>
          </div>
          {change.error ? <Notice tone="bad">{message(change.error)}</Notice> : null}
          <Button type="submit" busy={change.isPending}>Change the password</Button>
        </form>
      </Panel>
      <Panel title="Delete your account" note="Your name and email are removed. Entries in audit trails keep a neutral label, because they cannot be changed."><Button tone="danger" icon={Trash2} onClick={() => setLeaving(true)}>Delete my account</Button></Panel>
      <Dialog open={leaving} onClose={() => setLeaving(false)} title="Delete your account?" footer={<><Button tone="ghost" onClick={() => setLeaving(false)}>Keep it</Button><Button tone="danger" disabled={!password} busy={remove.isPending} onClick={() => remove.mutate()}>Delete my account</Button></>}>
        <div className="space-y-4"><p>This cannot be undone.</p><Field label="Your password">{(p) => <Input {...p} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />}</Field>{remove.error ? <Notice tone="bad">{message(remove.error)}</Notice> : null}</div>
      </Dialog>
    </div>
  );
}
