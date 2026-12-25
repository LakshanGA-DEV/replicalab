"use client";

import { Bell, Bot, Database, FileText, FlaskConical, FolderKanban, Gauge, GitBranch, Home, LogOut, Menu, Moon, Search, Settings, ShieldCheck, Sun, Users, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, type S } from "@/lib/api";
import { ago } from "@/lib/format";
import { useApi, useSend, type Page } from "@/lib/hooks";
import { Logo, Mark } from "./logo";
import { setTheme } from "./providers";
import { cx, Dialog, Empty, Failure, IconButton, Input, Load, Loading, Status } from "./ui";

const links: [string, string, LucideIcon][][] = [
  [["/app", "Home", Home], ["/app/projects", "Projects", FolderKanban], ["/app/experiments", "Experiments", FlaskConical], ["/app/datasets", "Datasets", Database], ["/app/repositories", "Repositories", GitBranch], ["/app/reports", "Reports", FileText]],
  [["/app/evaluation", "Evaluation lab", ShieldCheck], ["/app/agents", "Agents", Bot], ["/app/usage", "Usage", Gauge], ["/app/collaborators", "Collaborators", Users], ["/app/settings", "Settings", Settings]],
];

function Navigation({ close }: { close?: () => void }) {
  const path = usePathname();
  return (
    <nav aria-label="Application" className="flex flex-1 flex-col gap-5 overflow-y-auto px-3 py-4">
      {links.map((group, i) => (
        <ul key={i} className={cx("space-y-0.5", i > 0 && "border-t border-line pt-5")}>
          {group.map(([href, label, Icon]) => {
            const active = href === "/app" ? path === href : path.startsWith(href);
            return (
              <li key={href}>
                <Link href={href} onClick={close} aria-current={active ? "page" : undefined}
                  className={cx("flex h-9 items-center gap-3 rounded-md px-3 text-[0.8125rem] font-medium transition-colors", active ? "bg-raised text-ink shadow-[inset_2px_0_0_var(--violet)]" : "text-mist hover:bg-raised/60 hover:text-ink")}>
                  <Icon size={17} aria-hidden className={active ? "text-[var(--violet-text)]" : ""} />{label}
                </Link>
              </li>
            );
          })}
        </ul>
      ))}
    </nav>
  );
}

function Finder({ open, close }: { open: boolean; close: () => void }) {
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  useEffect(() => { const t = setTimeout(() => setTerm(q.trim()), 200); return () => clearTimeout(t); }, [q]);
  const found = useApi<Page<S<"ProjectCard">>>(open ? `/projects?limit=8&q=${encodeURIComponent(term)}` : null);
  return (
    <Dialog open={open} onClose={close} title="Find a project">
      <Input type="search" aria-label="Project or paper title" placeholder="Project name or paper title" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="mt-3 min-h-40">
        <Load query={found}>{(page) => page.items.length ? (
          <ul>{page.items.map((p) => (
            <li key={p.id}><Link href={`/app/projects/${p.id}`} onClick={close} className="flex items-center justify-between gap-3 rounded-md px-3 py-2.5 hover:bg-raised">
              <span className="min-w-0"><span className="block truncate font-medium">{p.name}</span><span className="block truncate text-xs text-slate">{p.paper_title || p.next_step}</span></span>
              {p.outcome ? <Status state={p.outcome} plain /> : null}
            </Link></li>))}</ul>
        ) : <Empty title="Nothing found">Try a shorter part of the name.</Empty>}</Load>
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
              <span className="flex items-baseline gap-2">{!n.read_at ? <span className="size-2 shrink-0 self-center rounded-full bg-magenta" aria-label="Unread" /> : null}<span className="font-medium">{n.title}</span><time className="ml-auto text-xs whitespace-nowrap text-slate">{ago(n.created_at)}</time></span>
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
  const account = (
    <div className="flex items-center gap-3 border-t border-line p-4">
      <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full bg-[var(--violet-fill)] text-xs font-semibold text-white">{user.name.split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase()}</span>
      <span className="min-w-0 flex-1"><span className="block truncate text-[0.8125rem] font-medium">{user.name}</span><span className="block truncate text-xs text-slate">{user.email}</span></span>
      <IconButton label="Sign out" icon={LogOut} onClick={() => out.mutate()} />
    </div>
  );
  return (
    <div className="lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <a href="#content" className="sr-only z-50 rounded-md bg-raised px-4 py-2 focus:not-sr-only focus:fixed focus:top-3 focus:left-3">Skip to the content</a>
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-line bg-nebula lg:flex">
        <Link href="/app" className="flex h-16 shrink-0 items-center px-5" aria-label="ReplicaLab home"><Logo /></Link>
        <Navigation />
        {account}
      </aside>
      <div className="flex min-h-dvh min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-1 border-b border-line bg-void/85 px-3 backdrop-blur-md sm:px-6 lg:h-16 lg:px-8">
          <IconButton label="Open the menu" icon={Menu} className="lg:hidden" onClick={() => setPanel("menu")} />
          <Link href="/app" aria-label="ReplicaLab home" className="lg:hidden"><Mark size={26} /></Link>
          <button type="button" onClick={() => setPanel("find")} className="ml-auto flex h-9 items-center gap-2 rounded-md border border-line-strong bg-nebula px-3 text-[0.8125rem] text-slate hover:border-violet/60 sm:w-72 lg:ml-0">
            <Search size={15} aria-hidden /><span className="hidden sm:inline">Find a project</span><span className="sr-only sm:hidden">Find a project</span><kbd className="ml-auto hidden font-mono text-2xs sm:inline">Ctrl K</kbd>
          </button>
          <span className="lg:ml-auto" />
          <IconButton label={dark ? "Use the light theme" : "Use the dark theme"} icon={dark ? Sun : Moon} onClick={toggle} />
          <span className="relative">
            <IconButton label={unread ? `Notifications, ${unread} unread` : "Notifications"} icon={Bell} onClick={() => setPanel("news")} />
            {unread ? <span aria-hidden className="pointer-events-none absolute top-1 right-1 grid h-4 min-w-4 place-items-center rounded-full bg-[#c4147a] px-1 text-[0.625rem] font-semibold text-white">{unread > 9 ? "9+" : unread}</span> : null}
          </span>
        </header>
        <main id="content" ref={main} tabIndex={-1} className="mx-auto w-full max-w-[84rem] flex-1 px-4 py-6 outline-none sm:px-6 lg:px-8 lg:py-8">{children}</main>
      </div>
      <Dialog side open={panel === "menu"} onClose={() => setPanel(null)} title={<Logo />}>
        <div className="-mx-5 -my-4 flex min-h-full flex-col"><Navigation close={() => setPanel(null)} />{account}</div>
      </Dialog>
      <Finder open={panel === "find"} close={() => setPanel(null)} />
      <Notifications open={panel === "news"} close={() => setPanel(null)} />
    </div>
  );
}
