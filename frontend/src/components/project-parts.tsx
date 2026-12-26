"use client";

import { Quote, Send, Upload } from "lucide-react";
import { useId, useRef, useState, type DragEvent, type ReactNode } from "react";
import { api, type S } from "@/lib/api";
import { ago, bytes, words } from "@/lib/format";
import { useApi, useProject, useSend } from "@/lib/hooks";
import { Button, cx, Dialog, Empty, Field, Load, Panel, Select, Status, Tag, Textarea } from "./ui";

export function FileDrop({ accept, hint, file, onFile, label }: { accept: string; hint: string; file: File | null; onFile: (f: File | null) => void; label: string }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); onFile(e.dataTransfer.files[0] ?? null); };
  return (
    <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}
      className={cx("flex flex-col items-center rounded-lg border border-dashed px-5 py-7 text-center transition-colors", over ? "border-coral bg-coral/10" : "border-line-strong")}>
      <Upload size={20} aria-hidden className="mb-2 text-slate" />
      <input ref={input} id={id} type="file" accept={accept} aria-label={label} className="sr-only" onChange={(e) => onFile(e.target.files?.[0] ?? null)} />
      {file ? <p className="font-medium break-all">{file.name} <span className="font-normal text-slate">{bytes(file.size)}</span></p> : <p className="font-medium">Drop the file here</p>}
      <p className="mt-0.5 text-xs text-slate">{hint}</p>
      <Button small className="mt-3" onClick={() => input.current?.click()}>{file ? "Choose another file" : "Choose a file"}</Button>
    </div>
  );
}

type Evidence = { page: number | null; location: string; quote: string; method?: string; verified?: boolean };

/** Coral at the edge always means: this is what the paper says. */
export function EvidenceQuote({ evidence, compact }: { evidence: Evidence; compact?: boolean }) {
  return (
    <blockquote className={cx("rounded-r-md border-l-2 border-coral bg-coral/5 px-3", compact ? "py-1.5 text-xs" : "py-2.5 text-[0.8125rem]")}>
      <p className="break-words">{evidence.quote}</p>
      <footer className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-slate">
        <Quote size={11} aria-hidden />
        <cite className="not-italic">{evidence.page ? `Page ${evidence.page}` : "No page"}{evidence.location ? `, ${evidence.location}` : ""}</cite>
        {evidence.verified === false ? <Tag>Quote not found word for word</Tag> : null}
      </footer>
    </blockquote>
  );
}

type Subject = S<"CommentIn">["subject_type"];

export function Comments({ project, type, subject }: { project: string; type: Subject; subject: string }) {
  const { can } = useProject(project);
  const [text, setText] = useState("");
  const list = useApi<S<"CommentOut">[]>(`/projects/${project}/comments?subject_id=${subject}`);
  const send = useSend(() => api(`/projects/${project}/comments`, { json: { subject_type: type, subject_id: subject, body: text } }), { then: () => setText("") });
  return (
    <Panel title="Discussion">
      <Load query={list} rows={2}>{(all) => all.length ? (
        <ol className="mb-4 space-y-3.5">{all.map((c) => (
          <li key={c.id}><p className="text-xs text-slate"><span className="font-medium text-ink">{c.author}</span> {ago(c.created_at)}</p><p className="mt-0.5 break-words whitespace-pre-wrap">{c.body}</p></li>))}</ol>
      ) : <p className="mb-4 text-mist">No comments yet.</p>}</Load>
      {can("comment") ? (
        <form onSubmit={(e) => { e.preventDefault(); if (text.trim()) send.mutate(); }}>
          <Textarea aria-label="Comment" placeholder="Write a comment" rows={2} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} />
          <div className="mt-2 text-right"><Button small type="submit" icon={Send} busy={send.isPending} disabled={!text.trim()}>Comment</Button></div>
        </form>
      ) : null}
    </Panel>
  );
}

export function Reviews({ project, type, subject }: { project: string; type: "methodology" | "experiment"; subject: string }) {
  const { can } = useProject(project);
  const [asking, setAsking] = useState(false);
  const [who, setWho] = useState("");
  const list = useApi<S<"ReviewOut">[]>(`/projects/${project}/reviews`);
  const members = useApi<S<"MemberOut">[]>(asking ? `/projects/${project}/members` : null);
  const able = members.data?.filter((m) => ["OWNER", "ADMINISTRATOR", "REVIEWER"].includes(m.role)) ?? [];
  const send = useSend(() => api(`/projects/${project}/reviews`, { json: { reviewer_id: who || able[0]?.user_id, subject_type: type, subject_id: subject } }), { text: "Review requested.", then: () => setAsking(false) });
  const mine = list.data?.filter((r) => r.subject_id === subject) ?? [];
  if (!mine.length && !can("edit")) return null;
  return (
    <Panel title="Reviews" action={can("edit") ? <Button small onClick={() => setAsking(true)}>Ask for a review</Button> : null}>
      {mine.length ? <ul className="space-y-3">{mine.map((r) => (
        <li key={r.id}><div className="flex flex-wrap items-center justify-between gap-2"><span className="font-medium">{r.reviewer}</span><Status state={r.decision} /></div>{r.feedback ? <p className="mt-1 text-mist">{r.feedback}</p> : null}</li>))}</ul>
        : <p className="text-mist">Nobody has reviewed this {type} yet.</p>}
      <Dialog open={asking} onClose={() => setAsking(false)} title="Ask for a review" footer={<Button tone="primary" busy={send.isPending} disabled={!able.length} onClick={() => send.mutate()}>Send request</Button>}>
        <Load query={members}>{() => able.length ? <Field label="Reviewer">{(p) => <Select {...p} value={who || able[0]!.user_id} onChange={(e) => setWho(e.target.value)}>{able.map((m) => <option key={m.user_id} value={m.user_id}>{m.name} ({words(m.role).toLowerCase()})</option>)}</Select>}</Field>
          : <Empty title="No reviewers">Invite a reviewer in the project settings first.</Empty>}</Load>
      </Dialog>
    </Panel>
  );
}

export const Split = ({ children, aside }: { children: ReactNode; aside: ReactNode }) => (
  <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_21rem]"><div className="min-w-0 space-y-5">{children}</div><aside className="min-w-0 space-y-5">{aside}</aside></div>
);
