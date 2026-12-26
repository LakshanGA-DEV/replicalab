"use client";

import { Bell, Bot, ChevronDown, ChevronRight, Database, FileText, FlaskConical, FolderKanban, Gauge, GitBranch, Home, LogOut, Menu, Moon, Search, Settings, ShieldCheck, Sun, Users, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, type S } from "@/lib/api";
import { ago, words } from "@/lib/format";
import { useApi, useSend, type Page } from "@/lib/hooks";
import { Logo } from "./logo";
import { setTheme } from "./providers";
import { cx, Dialog, Empty, Failure, IconButton, Input, Load, Loading, Status } from "./ui";

const links: [string, string, LucideIcon][] = [
  ["/app", "Home", Home], ["/app/projects", "Research Projects", FolderKanban], ["/app/experiments", "Experiments", FlaskConical], ["/app/datasets", "Datasets", Database],
  ["/app/repositories", "Repositories", GitBranch], ["/app/reports", "Reports", FileText], ["/app/collaborators", "Collaborators", Users], ["/app/evaluation", "Evaluation Lab", ShieldCheck],
];
const more: [string, string, LucideIcon][] = [["/app/settings", "Settings", Settings], ["/app/usage", "Usage", Gauge], ["/app/agents", "Agents", Bot]];

function Row({ href, label, icon: Icon, close }: { href: string; label: string; icon: LucideIcon; close?: () => void }) {
  const path = usePathname();
  const active = href === "/app" ? path === href : path.startsWith(href);
  return (
    <Link href={href} onClick={close} aria-current={active ? "page" : undefined}
      className={cx("flex h-10 items-center gap-3.5 rounded-lg border px-3.5 text-sm font-medium transition-colors", active ? "here" : "border-transparent text-ink/90 hover:bg-raised/70 hover:text-ink")}>
      <Icon size={18} aria-hidden strokeWidth={1.8} className={active ? "text-coral" : "text-mist"} />{label}
    </Link>
  );
}

function Navigation({ close }: { close?: () => void }) {
  return (
    <nav aria-label="Application" className="flex flex-1 flex-col overflow-y-auto px-4 pb-3">
      <ul className="space-y-1">{links.map(([href, label, icon]) => <li key={href}><Row href={href} label={label} icon={icon} close={close} /></li>)}</ul>
      <hr className="mx-1 my-5 border-line-strong" />
      <ul className="mt-auto space-y-1"><li><Row href="/app/settings" label="Settings" icon={Settings} close={close} /></li></ul>
    </nav>
  );
}

const initials = (name: string) => name.split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase();
const Avatar = ({ name, size = "size-9" }: { name: string; size?: string }) => <span aria-hidden className={cx("grid shrink-0 place-items-center rounded-full bg-[var(--coral-fill)] text-xs font-semibold text-[var(--on-coral)]", size)}>{initials(name)}</span>;

/** The card at the foot of the sidebar. It opens upwards. */
function Account({ name, role, out, close }: { name: string; role: string; out: () => void; close?: () => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => { if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false); };
    addEventListener("pointerdown", away);
    addEventListener("keydown", away);
    return () => { removeEventListener("pointerdown", away); removeEventListener("keydown", away); };
  }, [open]);
  const row = "flex w-full items-center gap-3 rounded-md px-3 py-2 text-[0.8125rem] text-mist hover:bg-raised hover:text-ink";
  return (
    <div ref={box} className="relative m-4 mt-1">
      {open ? (
        <div className="panel absolute inset-x-0 bottom-full z-10 mb-2 p-1.5 shadow-2xl">
          {more.map(([href, label, Icon]) => <Link key={href} href={href} className={row} onClick={() => { setOpen(false); close?.(); }}><Icon size={16} aria-hidden />{label === "Settings" ? "Account settings" : label}</Link>)}
          <button type="button" className={row} onClick={out}><LogOut size={16} aria-hidden />Sign out</button>
        </div>
      ) : null}
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="tile flex w-full items-center gap-3 p-3 text-left hover:border-line-strong">
        <Avatar name={name} />
        <span className="min-w-0 flex-1"><span className="block truncate text-[0.8125rem] font-medium">{name}</span><span className="block truncate text-xs text-slate">{role}</span><span className="sr-only">Account menu</span></span>
        <ChevronDown size={16} aria-hidden className={cx("shrink-0 text-mist transition-transform", open && "rotate-180")} />
      </button>
    </div>
  );
}

/** Where the reader is: "Projects > name of the project". */
function Crumbs() {
  const path = usePathname();
  const [, , area, id] = path.split("/");
  const inside = area === "projects" && id && id !== "new" ? id : null;
  const project = useApi<S<"ProjectOut">>(inside ? `/projects/${inside}` : null, { staleTime: 30_000 });
  const label = [...links, ...more].find(([href]) => href === `/app/${area}`)?.[1] ?? "Home";
  return (
    <nav aria-label="Breadcrumb" className="hidden min-w-0 flex-1 lg:block">
      <ol className="flex items-center gap-2.5 text-[0.8125rem]">
        {inside || id === "new" ? <li><Link href="/app/projects" className="hover:underline">Projects</Link></li> : <li aria-current="page">{label}</li>}
        {inside || id === "new" ? <><li aria-hidden><ChevronRight size={14} className="text-slate" /></li><li className="min-w-0 truncate" aria-current="page">{id === "new" ? "New project" : project.data?.name}</li></> : null}
      </ol>
    </nav>
  );
}

function Finder({ open, close }: { open: boolean; close: () => void }) {
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  useEffect(() => { const t = setTimeout(() => setTerm(q.trim()), 200); return () => clearTimeout(t); }, [q]);
  const search = encodeURIComponent(term);
  const projects = useApi<Page<S<"ProjectCard">>>(open ? `/projects?limit=6&q=${search}` : null);
  const experiments = useApi<Page<S<"ExperimentCard">>>(open && term ? `/experiments?limit=5&q=${search}` : null);
  const pages = term ? [...links, ...more].filter(([, label]) => label.toLowerCase().includes(term.toLowerCase())) : [];
  const row = "flex items-center justify-between gap-3 rounded-md px-3 py-2.5 hover:bg-raised";
  const title = "mt-3 mb-1 px-3 text-xs font-medium text-slate";
  const nothing = projects.data && !projects.data.items.length && !experiments.data?.items.length && !pages.length;
  return (
    <Dialog open={open} onClose={close} title="Search">
      <Input type="search" aria-label="Search papers, projects and experiments" placeholder="Title of a paper, project or experiment" value={q} onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); close(); } }} /* The browser would only empty the field. */ />
      <div className="mt-1 min-h-48">
        <Load query={projects}>{(page) => (
          <>
            {page.items.length ? <><h3 className={title}>Projects and papers</h3><ul>{page.items.map((p) => (
              <li key={p.id}><Link href={`/app/projects/${p.id}`} onClick={close} className={row}>
                <span className="min-w-0"><span className="block truncate font-medium">{p.name}</span><span className="block truncate text-xs text-slate">{p.paper_title || p.next_step}</span></span>
                {p.outcome ? <Status state={p.outcome} plain /> : null}
              </Link></li>))}</ul></> : null}
            {experiments.data?.items.length ? <><h3 className={title}>Experiments</h3><ul>{experiments.data.items.map((e) => (
              <li key={e.id}><Link href={`/app/projects/${e.project_id}/experiments/${e.id}`} onClick={close} className={row}>
                <span className="min-w-0"><span className="block truncate font-medium">#{e.number} {e.name}</span><span className="block truncate text-xs text-slate">{e.project_name}</span></span><Status state={e.state} plain />
              </Link></li>))}</ul></> : null}
            {pages.length ? <><h3 className={title}>Pages</h3><ul>{pages.map(([href, label, Icon]) => <li key={href}><Link href={href} onClick={close} className={row}><span className="flex items-center gap-2.5"><Icon size={16} aria-hidden className="text-coral" />{label}</span></Link></li>)}</ul></> : null}
            {nothing ? <Empty title="Nothing found">Try a shorter part of the name.</Empty> : null}
          </>
        )}</Load>
      </div>
    </Dialog>
  );
}

function Notifications({ open, close }: { open: boolean; close: () => void }) {
  const list = useApi<Page<S<"NotificationOut">>>(open ? "/notifications?limit=40" : null);
  const read = useSend(() => api("/notifications/read", { method: "POST" }));
  return (
    <Dialog side open={open} onClose={close} title="Notifications" footer={list.data?.items.some((n) => !n.read_at) ? <button type="button" className="link text-[0.8125rem] font-medium" onClick={() => read.mutate()}>Mark all as read</button> : null}>
      <Load query={list}>{(page) => page.items.length ? (
        <ul className="-mx-2">{page.items.map((n) => (
          <li key={n.id} className="border-b border-line last:border-0">
            <Link href={n.link || "/app"} onClick={close} className="block rounded-md px-3 py-3 hover:bg-raised">
              <span className="flex items-baseline gap-2">{!n.read_at ? <span className="size-2 shrink-0 self-center rounded-full bg-amber" aria-label="Unread" /> : null}<span className="font-medium">{n.title}</span><time className="ml-auto text-xs whitespace-nowrap text-slate">{ago(n.created_at)}</time></span>
              {n.body ? <span className="mt-0.5 block text-[0.8125rem] text-mist">{n.body}</span> : null}
            </Link>
          </li>))}</ul>
      ) : <Empty icon={Bell} title="You are up to date">Finished runs, invitations and reviews appear here.</Empty>}</Load>
    </Dialog>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const me = useApi<S<"MeOut">>("/me", { staleTime: 15_000, refetchInterval: 20_000, retry: false });
  const router = useRouter();
  const path = usePathname();
  const [panel, setPanel] = useState<"menu" | "find" | "news" | null>(null);
  const [dark, setDark] = useState(true);
  const [mac, setMac] = useState(true);
  useEffect(() => setMac(/mac|iphone|ipad/i.test(navigator.userAgent)), []); // eslint-disable-line react-hooks/set-state-in-effect
  const main = useRef<HTMLElement>(null);
  const signedOut = me.error instanceof ApiError && me.error.status === 401;
  useEffect(() => { if (signedOut) router.replace(`/login?next=${encodeURIComponent(path)}`); }, [signedOut, router, path]);
  const theme = me.data?.user.theme;
  useEffect(() => {
    if (!theme) return;
    setTheme(theme === "light" ? "light" : "dark");
    setDark(theme !== "light"); // eslint-disable-line react-hooks/set-state-in-effect
  }, [theme]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPanel("find"); } };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);
  const out = useSend(() => api("/auth/logout", { method: "POST" }), { then: () => { location.replace("/login"); } });
  const save = useSend((t: "dark" | "light") => api("/me", { method: "PATCH", json: { theme: t } }));
  if (signedOut || (me.isPending && !me.data)) return <div className="grid min-h-dvh place-items-center"><div className="w-64"><Loading rows={3} label="Opening your lab" /></div></div>;
  if (!me.data) return <div className="grid min-h-dvh place-items-center"><Failure error={me.error} retry={() => void me.refetch()} /></div>;
  const { user, unread_notifications: unread } = me.data;
  const toggle = () => { const t = dark ? "light" : "dark"; setDark(!dark); setTheme(t); save.mutate(t); };
  const role = me.data.organizations[0] ? words(me.data.organizations[0].role) : "Researcher";
  const account = (close?: () => void) => <Account name={user.name} role={role} out={() => out.mutate()} close={close} />;
  const bell = (
    <span className="relative">
      <IconButton label={unread ? `Notifications, ${unread} unread` : "Notifications"} icon={Bell} onClick={() => setPanel("news")} className="text-ink" />
      {unread ? <span aria-hidden className="pointer-events-none absolute top-0.5 right-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-[var(--coral-fill)] px-1 text-[0.625rem] font-semibold text-[var(--on-coral)]">{unread > 9 ? "9+" : unread}</span> : null}
    </span>
  );
  return (
    <div className="lg:grid lg:grid-cols-[15.5rem_minmax(0,1fr)] lg:p-3">
      <div aria-hidden className="frame" />
      <a href="#content" className="sr-only z-50 rounded-md bg-raised px-4 py-2 focus:not-sr-only focus:fixed focus:top-5 focus:left-5">Skip to the content</a>
      <aside className="sticky top-3 hidden h-[calc(100dvh-1.5rem)] flex-col rounded-l-2xl border-r border-line bg-nebula lg:flex">
        <Link href="/app" className="flex shrink-0 items-center px-6 pt-5 pb-5"><Logo line size={36} /><span className="sr-only">home</span></Link>
        <Navigation />
        {account()}
      </aside>
      <div className="flex min-h-dvh min-w-0 flex-col lg:min-h-[calc(100dvh-1.5rem)]">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-1 border-b border-line bg-void/85 px-2 backdrop-blur-md sm:px-6 lg:top-3 lg:h-16 lg:gap-3 lg:rounded-tr-2xl lg:border-b-0 lg:px-8">
          <IconButton label="Open the menu" icon={Menu} className="text-ink lg:hidden" onClick={() => setPanel("menu")} />
          <Link href="/app" className="flex items-center lg:hidden"><Logo size={24} /><span className="sr-only">home</span></Link>
          <Crumbs />
          <button type="button" onClick={() => setPanel("find")} className="hidden h-9 min-w-0 items-center gap-2.5 rounded-lg border border-line-strong bg-raised/50 px-3 text-[0.8125rem] text-slate hover:border-coral/60 md:ml-auto md:flex md:w-72 xl:w-96">
            <Search size={16} aria-hidden className="shrink-0 text-ink" /><span className="truncate">Search papers, projects, experiments…</span><kbd className="ml-auto rounded border border-line-strong px-1.5 font-mono text-2xs whitespace-nowrap">{mac ? "⌘K" : "Ctrl K"}</kbd>
          </button>
          <span className="ml-auto md:hidden" />
          {bell}
          <button type="button" onClick={toggle} aria-label={dark ? "Use the light theme" : "Use the dark theme"} title={dark ? "Use the light theme" : "Use the dark theme"} className="hidden size-9 shrink-0 place-items-center rounded-md hover:bg-raised lg:grid"><span aria-hidden className="size-4 rounded-full bg-[conic-gradient(from_200deg,#00e5c6,#ffc857,#ff6b6b,#00e5c6)] ring-1 ring-line-strong" /></button>
          <Link href="/app/settings" className="grid size-10 place-items-center lg:hidden"><Avatar name={user.name} size="size-8" /><span className="sr-only">Account settings</span></Link>
        </header>
        <main id="content" ref={main} tabIndex={-1} className="mx-auto w-full max-w-[92rem] flex-1 px-4 py-5 outline-none sm:px-6 lg:px-8 lg:pt-2 lg:pb-8">{children}</main>
      </div>
      <Dialog side="left" open={panel === "menu"} onClose={() => setPanel(null)} title={<Logo size={28} />}>
        <div className="-mx-5 -my-4 flex min-h-full flex-col">
          <button type="button" onClick={() => setPanel("find")} className="mx-4 mt-4 mb-3 flex h-10 items-center gap-2.5 rounded-lg border border-line-strong bg-raised/50 px-3 text-[0.8125rem] text-slate"><Search size={16} aria-hidden className="text-ink" />Search papers, projects…</button>
          <Navigation close={() => setPanel(null)} />
          <button type="button" onClick={toggle} className="mx-4 flex h-10 items-center gap-3.5 rounded-lg px-3.5 text-sm font-medium hover:bg-raised">{dark ? <Sun size={18} aria-hidden /> : <Moon size={18} aria-hidden />}{dark ? "Light theme" : "Dark theme"}</button>
          {account(() => setPanel(null))}
        </div>
      </Dialog>
      <Finder open={panel === "find"} close={() => setPanel(null)} />
      <Notifications open={panel === "news"} close={() => setPanel(null)} />
    </div>
  );
}
