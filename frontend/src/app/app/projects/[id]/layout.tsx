"use client";

import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";
import { cx, Failure, Loading, Tag } from "@/components/ui";
import { words } from "@/lib/format";
import { useProject } from "@/lib/hooks";

const tabs = [["", "Overview"], ["paper", "Paper"], ["methodology", "Methodology"], ["graph", "Graph"], ["datasets", "Datasets"], ["repository", "Repository"], ["experiments", "Experiments"], ["verification", "Verification"], ["reports", "Reports"], ["audit", "Audit"], ["settings", "Settings"]] as const;

export default function ProjectLayout({ children }: { children: ReactNode }) {
  const { id } = useParams<{ id: string }>();
  const path = usePathname();
  const project = useProject(id);
  const here = path.split("/")[4] ?? "";
  const nav = useRef<HTMLUListElement>(null);
  useEffect(() => {
    // Only the tab strip scrolls. scrollIntoView would move the page as well.
    const active = nav.current?.querySelector<HTMLElement>("[aria-current=page]");
    if (active && nav.current) nav.current.scrollLeft = active.offsetLeft - nav.current.clientWidth / 2 + active.clientWidth / 2;
  }, [here, project.data]);
  if (project.error && !project.data) return <Failure error={project.error} retry={() => void project.refetch()} />;
  if (!project.data) return <Loading rows={5} label="Opening the project" />;
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1">
        <Link href="/app/projects" className="text-[0.8125rem] text-slate hover:text-ink">Projects</Link>
        <span aria-hidden className="text-slate">/</span>
        <span className="font-display text-base font-semibold">{project.data.name}</span>
        {project.data.is_demo ? <Tag tone="orange">Synthetic</Tag> : null}
        <span className="ml-auto text-xs text-slate">Your role: {words(project.data.role).toLowerCase()}</span>
      </div>
      <nav aria-label="Project" className="-mx-4 mb-7 border-b border-line px-4 sm:mx-0 sm:px-0">
        <ul ref={nav} className="relative flex overflow-x-auto [scrollbar-width:none]">
          {tabs.map(([key, label]) => (
            <li key={key}>
              <Link href={`/app/projects/${id}${key ? `/${key}` : ""}`} aria-current={here === key ? "page" : undefined}
                className={cx("block border-b-2 px-3 py-2.5 text-[0.8125rem] font-medium whitespace-nowrap transition-colors", here === key ? "border-violet text-ink" : "border-transparent text-mist hover:text-ink")}>{label}</Link>
            </li>
          ))}
        </ul>
      </nav>
      {children}
    </>
  );
}
