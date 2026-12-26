"use client";

import { Check, Copy, Download, EllipsisVertical, FileText, FlaskConical, Play, Settings, Share2 } from "lucide-react";
import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ProjectTile } from "@/components/project-tile";
import { cx, Dialog, Failure, Button, IconButton, Input, LinkButton, Loading, Status, Tag } from "@/components/ui";
import type { S } from "@/lib/api";
import type { Board } from "@/lib/board";
import { modelName, words } from "@/lib/format";
import { useApi, useProject } from "@/lib/hooks";

const tabs = [["", "Overview"], ["paper", "Paper & Evidence"], ["methodology", "Methodology"], ["graph", "Knowledge Graph"], ["datasets", "Dataset"], ["repository", "Repository"], ["experiments", "Experiments"], ["verification", "Verification"], ["audit", "Audit Trail"]] as const;
/** Opens on a click, closes on Escape, on a choice and on a click elsewhere. */
function More({ children }: { children: (close: () => void) => ReactNode }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => { if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false); };
    addEventListener("pointerdown", away);
    addEventListener("keydown", away);
    return () => { removeEventListener("pointerdown", away); removeEventListener("keydown", away); };
  }, [open]);
  return (
    <div ref={box} className="relative">
      <IconButton label="More of this project" icon={EllipsisVertical} aria-expanded={open} className="text-ink" onClick={() => setOpen(!open)} />
      {open ? <div className="panel absolute right-0 z-20 mt-1.5 w-52 p-1.5 shadow-2xl">{children(() => setOpen(false))}</div> : null}
    </div>
  );
}

function Share({ id, open, close }: { id: string; open: boolean; close: () => void }) {
  const [copied, setCopied] = useState(false);
  const link = typeof location === "undefined" ? "" : `${location.origin}/app/projects/${id}`;
  return (
    <Dialog open={open} onClose={close} title="Share this project" footer={<LinkButton tone="secondary" href={`/app/projects/${id}/settings#people`} onClick={close}>Invite people</LinkButton>}>
      <p className="mb-3 text-mist">The link opens the project for its members. Everybody else has to be invited first.</p>
      <div className="flex gap-2"><Input readOnly aria-label="Link to this project" value={link} onFocus={(e) => e.target.select()} /><Button icon={copied ? Check : Copy} onClick={() => void navigator.clipboard?.writeText(link).then(() => setCopied(true))}>{copied ? "Copied" : "Copy"}</Button></div>
    </Dialog>
  );
}

export default function ProjectLayout({ children }: { children: ReactNode }) {
  const { id } = useParams<{ id: string }>();
  const path = usePathname();
  const project = useProject(id);
  const overview = useApi<S<"OverviewOut">>(`/projects/${id}/overview`, { staleTime: 4000 });
  const [sharing, setSharing] = useState(false);
  const here = path.split("/")[4] ?? "";
  const nav = useRef<HTMLUListElement>(null);
  useEffect(() => {
    // Only the tab strip scrolls. scrollIntoView would move the page as well.
    const active = nav.current?.querySelector<HTMLElement>("[aria-current=page]");
    if (active && nav.current) nav.current.scrollLeft = active.offsetLeft - nav.current.clientWidth / 2 + active.clientWidth / 2;
  }, [here, project.data]);
  if (project.error && !project.data) return <Failure error={project.error} retry={() => void project.refetch()} />;
  if (!project.data) return <Loading rows={5} label="Opening the project" />;
  const p = project.data;
  const board = overview.data?.board as Board | undefined;
  const paper = overview.data?.paper as { title: string } | null | undefined;
  const outcome = (overview.data?.latest_verification as { outcome: string } | null | undefined)?.outcome;
  const field = (key: string) => board?.specification?.fields.find((f) => f.key === key)?.value;
  const model = field("model");
  const chips = [p.domain, field("task"), typeof model === "string" ? modelName(model) : null, field("framework")].filter((v): v is string => typeof v === "string" && v.length > 0 && v.length < 40);
  const about = p.objective || (paper && paper.title !== p.name ? paper.title : p.description);
  const item = "flex items-center gap-3 rounded-md px-3 py-2 text-[0.8125rem] text-mist hover:bg-raised hover:text-ink";
  return (
    <>
      <header className="mb-4 flex items-start gap-3.5 sm:gap-5">
        <ProjectTile about={`${p.domain} ${p.name} ${paper?.title ?? ""}`} />
        <div className="min-w-0 flex-1">
          <h1 className="text-lg leading-snug font-semibold tracking-tight sm:text-[1.625rem] sm:leading-tight">{p.name}</h1>
          {about ? <p className="mt-0.5 line-clamp-1 max-w-[80ch] text-[0.8125rem] text-mist max-sm:hidden">{about}</p> : null}
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {chips.map((c, i) => <span key={c} className={cx("rounded-full border px-2.5 py-0.5 text-xs font-medium max-sm:hidden", i % 3 === 2 ? "border-coral/50 bg-coral/12 text-ink" : "border-line-strong bg-raised text-ink")}>{c.charAt(0).toUpperCase() + c.slice(1)}</span>)}
            {outcome ? <span className="sm:hidden"><Status state={outcome} /></span> : null}
            {p.is_demo ? <Tag tone="amber">Synthetic study</Tag> : null}
            <span className="text-xs text-slate max-sm:hidden">Your role: {words(p.role).toLowerCase()}</span>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2 sm:mt-1 lg:gap-3">
          <Button icon={Share2} className="max-lg:hidden" onClick={() => setSharing(true)}>Share</Button>
          <a className="inline-flex h-10 items-center gap-2 rounded-md border border-line-strong bg-raised/60 px-4 text-sm font-medium hover:border-coral max-lg:hidden" href={`/api/v1/projects/${id}/export`} download><Download size={16} aria-hidden />Export</a>
          {project.can("edit") ? <LinkButton tone="primary" icon={Play} className="max-sm:hidden" href={`/app/projects/${id}/experiments/new`}>Run Experiment</LinkButton> : null}
          <More>{(close) => (
            <>
              {project.can("edit") ? <Link className={cx(item, "sm:hidden")} href={`/app/projects/${id}/experiments/new`} onClick={close}><FlaskConical size={16} aria-hidden />Run an experiment</Link> : null}
              <Link className={item} href={`/app/projects/${id}/reports`} onClick={close}><FileText size={16} aria-hidden />Project reports</Link>
              <button type="button" className={cx(item, "w-full lg:hidden")} onClick={() => { close(); setSharing(true); }}><Share2 size={16} aria-hidden />Share</button>
              <a className={cx(item, "lg:hidden")} href={`/api/v1/projects/${id}/export`} download onClick={close}><Download size={16} aria-hidden />Export</a>
              <Link className={item} href={`/app/projects/${id}/settings`} onClick={close}><Settings size={16} aria-hidden />People and settings</Link>
            </>
          )}</More>
        </div>
      </header>
      <nav aria-label="Project" className="-mx-4 mb-5 border-b border-line-strong px-4 sm:mx-0 sm:px-0">
        <ul ref={nav} className="relative flex overflow-x-auto [scrollbar-width:none]">
          {tabs.map(([key, label]) => (
            <li key={key}>
              <Link href={`/app/projects/${id}${key ? `/${key}` : ""}`} aria-current={here === key ? "page" : undefined}
                className={cx("block border-b-[3px] px-3.5 py-2.5 text-sm font-medium whitespace-nowrap transition-colors xl:px-4", here === key ? "border-coral text-coral" : "border-transparent text-ink/90 hover:text-coral")}>{label}</Link>
            </li>
          ))}
        </ul>
      </nav>
      {children}
      <Share id={id} open={sharing} close={() => setSharing(false)} />
    </>
  );
}
