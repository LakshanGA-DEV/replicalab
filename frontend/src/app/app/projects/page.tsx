"use client";

import { FolderKanban, Plus, Sparkle } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, Empty, Input, LinkButton, Load, PageHeader, Status, Tag } from "@/components/ui";
import type { S } from "@/lib/api";
import { ago } from "@/lib/format";
import { useApi, type Page } from "@/lib/hooks";
import { useDemo } from "../page";

export default function Projects() {
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(24);
  const query = useApi<Page<S<"ProjectCard">>>(`/projects?limit=${limit}&q=${encodeURIComponent(q)}`, { placeholderData: (old) => old });
  const demo = useDemo();
  return (
    <>
      <PageHeader title="Projects" note="One project for every paper you want to reproduce."
        actions={<><Button icon={Sparkle} busy={demo.isPending} onClick={() => demo.mutate()}>Demonstration</Button><LinkButton href="/app/projects/new" tone="primary" icon={Plus}>New project</LinkButton></>} />
      <Input type="search" aria-label="Filter projects" placeholder="Filter by name, field or paper title" value={q} onChange={(e) => setQ(e.target.value)} className="mb-5 max-w-md" />
      <Load query={query}>{(page) => page.items.length ? (
        <>
          <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{page.items.map((p) => (
            <li key={p.id}>
              <Link href={`/app/projects/${p.id}`} className="panel lift flex h-full flex-col p-5">
                <span className="flex items-start justify-between gap-3"><span className="font-display text-base font-semibold">{p.name}</span>{p.is_demo ? <Tag tone="orange">Synthetic</Tag> : null}</span>
                <span className="mt-1 line-clamp-2 text-[0.8125rem] text-mist">{p.paper_title || "No paper yet"}</span>
                <span className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-5">{p.outcome ? <Status state={p.outcome} /> : <span className="text-[0.8125rem] text-[var(--magenta-text)]">{p.next_step}</span>}<span className="text-xs text-slate">{ago(p.updated_at)}</span></span>
              </Link>
            </li>))}</ul>
          {page.total > page.items.length ? <div className="mt-6 text-center"><Button onClick={() => setLimit(limit + 24)} busy={query.isFetching}>Show more</Button></div> : null}
        </>
      ) : <div className="panel"><Empty icon={FolderKanban} title={q ? "No project matches" : "No projects yet"}>{q ? "Try another word." : "Create one, or open the demonstration."}</Empty></div>}</Load>
    </>
  );
}
