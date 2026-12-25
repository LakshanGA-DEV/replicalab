"use client";

import { UserMinus } from "lucide-react";
import { useState } from "react";
import { api, type S } from "@/lib/api";
import { words } from "@/lib/format";
import { useMe, useSend } from "@/lib/hooks";
import { Button, Field, IconButton, Input, Select } from "./ui";

export const ROLES = ["VIEWER", "REVIEWER", "RESEARCHER", "ADMINISTRATOR", "OWNER"] as const;
export const roleText: Record<string, string> = { VIEWER: "Reads everything", REVIEWER: "Reads, comments and reviews", RESEARCHER: "Edits, approves and runs", ADMINISTRATOR: "Also manages people and settings", OWNER: "Can also delete" };

/** `base` is the API path of the members, of a project or of an organization. */
export function Members({ list, base, role, manage }: { list: S<"MemberOut">[]; base: string; role: string; manage: boolean }) {
  const me = useMe();
  const rank = (r: string) => ROLES.indexOf(r as "VIEWER");
  const change = useSend(({ user, to }: { user: string; to: string }) => api(`${base}/${user}`, { method: "PATCH", json: { role: to } }), { text: "Role changed." });
  const remove = useSend((user: string) => api(`${base}/${user}`, { method: "DELETE" }), { text: "Access removed." });
  return (
    <ul className="divide-y divide-line">{list.map((m) => {
      const self = m.user_id === me.data?.user.id;
      const editable = manage && rank(role) >= rank(m.role);
      return (
        <li key={m.user_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
          <span className="min-w-0 flex-1 basis-48"><span className="block truncate font-medium">{m.name}{self ? " (you)" : ""}</span><span className="block truncate text-xs text-slate">{m.email}</span></span>
          {editable ? <Select aria-label={`Role of ${m.name}`} className="!w-40" value={m.role} onChange={(e) => change.mutate({ user: m.user_id, to: e.target.value })}>{ROLES.filter((r) => rank(r) <= rank(role)).map((r) => <option key={r} value={r}>{words(r)}</option>)}</Select> : <span className="text-mist">{words(m.role)}</span>}
          {editable || self ? <IconButton label={self ? "Leave" : `Remove ${m.name}`} icon={UserMinus} onClick={() => { if (confirm(self ? "Leave? You lose access." : `Remove ${m.name}?`)) remove.mutate(m.user_id); }} /> : null}
        </li>
      );
    })}</ul>
  );
}

export function AddPerson({ path, button, role, text, hint }: { path: string; button: string; role: string; text: string; hint?: string }) {
  const [email, setEmail] = useState("");
  const [as, setAs] = useState("RESEARCHER");
  const send = useSend(() => api(path, { json: { email, role: as } }), { text, then: () => setEmail("") });
  return (
    <form className="grid items-end gap-3 sm:grid-cols-[1fr_11rem_auto]" onSubmit={(e) => { e.preventDefault(); send.mutate(); }}>
      <Field label="Email">{(p) => <Input {...p} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
      <Field label="Role">{(p) => <Select {...p} value={as} onChange={(e) => setAs(e.target.value)}>{ROLES.filter((r) => ROLES.indexOf(r) <= ROLES.indexOf(role as "OWNER")).map((r) => <option key={r} value={r}>{words(r)}</option>)}</Select>}</Field>
      <Button type="submit" tone="primary" busy={send.isPending}>{button}</Button>
      <p className="text-xs text-slate sm:col-span-3">{words(as)}: {roleText[as]!.toLowerCase()}.{hint ? ` ${hint}` : ""}</p>
    </form>
  );
}
