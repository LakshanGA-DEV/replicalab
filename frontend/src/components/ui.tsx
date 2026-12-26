"use client";

import { Activity, AlertTriangle, ArrowRight, Ban, BarChart3, BookOpen, Boxes, Check, CircleDashed, CircleSlash, ClipboardCheck, Clock, Cpu, Database, FileText, FlaskConical, FolderKanban, GitBranch, HelpCircle, History, Inbox, Layers, ListChecks, Loader2, Lock, MessageSquare, Play, RotateCw, Ruler, Settings2, ShieldCheck, Sigma, Target, Upload, Users, X, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ComponentProps, type ReactNode } from "react";
import { ApiError, message } from "@/lib/api";
import { words } from "@/lib/format";

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");

/* --- Buttons --- */

type Tone = "primary" | "secondary" | "success" | "ghost" | "danger";
const tones: Record<Tone, string> = {
  primary: "primary",
  secondary: "border border-line-strong bg-raised/60 text-ink hover:border-coral",
  success: "border border-good/60 bg-good/5 text-good hover:bg-good/12",
  ghost: "text-mist hover:bg-raised hover:text-ink",
  danger: "border border-bad/50 text-bad hover:bg-bad/10",
};
const buttonClass = (tone: Tone, small?: boolean) =>
  cx("inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-45",
    small ? "h-8 px-3 text-[0.8125rem]" : "h-10 px-4 text-sm", tones[tone]);

export function Button({ tone = "secondary", small, busy, icon: Icon, children, className, disabled, ...rest }:
  ComponentProps<"button"> & { tone?: Tone; small?: boolean; busy?: boolean; icon?: LucideIcon }) {
  return (
    <button type="button" {...rest} disabled={disabled || busy} aria-busy={busy || undefined} className={cx(buttonClass(tone, small), className)}>
      {busy ? <Loader2 size={16} className="animate-spin" aria-hidden /> : Icon ? <Icon size={16} aria-hidden /> : null}
      {children}
    </button>
  );
}

export function LinkButton({ tone = "secondary", small, icon: Icon, children, className, ...rest }:
  ComponentProps<typeof Link> & { tone?: Tone; small?: boolean; icon?: LucideIcon }) {
  return (
    <Link {...rest} className={cx(buttonClass(tone, small), className)}>
      {Icon ? <Icon size={16} aria-hidden /> : null}
      {children}
    </Link>
  );
}

export function IconButton({ label, icon: Icon, className, ...rest }: ComponentProps<"button"> & { label: string; icon: LucideIcon }) {
  return (
    <button type="button" aria-label={label} title={label} {...rest}
      className={cx("grid size-9 shrink-0 place-items-center rounded-md text-mist transition-colors hover:bg-raised hover:text-ink disabled:opacity-40", className)}>
      <Icon size={18} aria-hidden />
    </button>
  );
}

/* --- Surfaces --- */

/** The sign in front of a panel title, chosen by what the title talks about. */
const signs: [RegExp, LucideIcon][] = [
  [/^status|progress$/i, Activity], [/^source|installation/i, Database], [/^version/i, History], [/question/i, HelpCircle], [/lab$/i, FlaskConical], [/preprocess|network/i, Layers], [/where it all/i, GitBranch],
  [/graph|connect/i, Boxes], [/workflow|progress|training|curve/i, Activity], [/compar|spread|distribut|statistic of|measured|results/i, BarChart3], [/statistic|confidence|uncertain/i, Sigma],
  [/decision|verification|check|criteria|review|attention/i, ClipboardCheck], [/audit|activity|history|timeline|record/i, History], [/dataset|data\b|column|rows|leak|preview|provenance/i, Database],
  [/repository|code|snapshot|commit|file/i, GitBranch], [/upload|add a|import/i, Upload], [/paper|abstract|claim|evidence|quote|text as/i, BookOpen], [/methodolog|specification|settings the/i, Layers],
  [/experiment|runs?\b|sandbox/i, FlaskConical], [/report|summary|objective|material|limitation/i, FileText], [/project/i, FolderKanban], [/member|people|invit|collaborat|team/i, Users], [/discussion|comment/i, MessageSquare],
  [/usage|worker|cpu|resource|system/i, Cpu], [/model|agent/i, Layers], [/metric|tolerance/i, Ruler], [/target|outcome/i, Target], [/safety|security|password|session/i, ShieldCheck], [/approve|start/i, Play], [/list|steps|plan/i, ListChecks],
];
export function Sign({ of, icon }: { of?: ReactNode; icon?: LucideIcon }) {
  const Icon = icon ?? (typeof of === "string" ? signs.find(([rx]) => rx.test(of))?.[1] : undefined) ?? Settings2;
  return <Icon size={18} aria-hidden className="mt-[3px] shrink-0 text-coral" strokeWidth={1.9} />;
}

export function Panel({ title, note, action, children, className, flush, id, icon, warm }:
  { title?: ReactNode; note?: ReactNode; action?: ReactNode; children?: ReactNode; className?: string; flush?: boolean; id?: string; icon?: LucideIcon; warm?: boolean }) {
  return (
    <section id={id} className={cx("panel min-w-0", warm && "warm", className)}>
      {title ? (
        <header className="px-5 pt-4 pb-3">
          <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
            <div className="flex min-w-0 flex-1 basis-36 gap-2.5"><Sign of={title} icon={icon} /><h2 className="min-w-0 text-base font-semibold">{title}</h2></div>
            {action}
          </div>
          {note ? <p className="mt-0.5 max-w-[72ch] pl-7 text-[0.8125rem] text-mist">{note}</p> : null}
        </header>
      ) : null}
      <div className={flush ? "" : cx("px-5 pb-5", !title && "pt-5")}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, note, actions }: { title: ReactNode; note?: ReactNode; actions?: ReactNode }) {
  // Inside a project the name of the project is the title of the page.
  const inside = /^\/app\/projects\/(?!new)[^/]+/.test(usePathname());
  const Title = inside ? "h2" : "h1";
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0 flex-1 basis-80">
        <Title className={cx("font-semibold tracking-tight", inside ? "text-xl" : "text-2xl sm:text-[1.625rem]")}>{title}</Title>
        {note ? <p className="mt-1 max-w-[70ch] text-mist">{note}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
    </header>
  );
}

/* --- Status --- */

type Mood = "good" | "warn" | "bad" | "idle" | "hold" | "live" | "ask";
const moods: Record<Mood, string> = {
  good: "text-good border-good/35 bg-good/10",
  warn: "text-warn border-warn/35 bg-warn/10",
  bad: "text-bad border-bad/35 bg-bad/10",
  idle: "text-idle border-idle/35 bg-idle/10",
  hold: "text-sky border-sky/35 bg-sky/10",
  live: "text-teal border-teal/35 bg-teal/10",
  ask: "text-amber border-amber/40 bg-amber/10",
};
const states: Record<string, [Mood, LucideIcon, string?]> = {
  REPRODUCED: ["good", Check], PARTIALLY_REPRODUCED: ["warn", CircleDashed], NOT_REPRODUCED: ["bad", X], BLOCKED: ["hold", Ban], INCONCLUSIVE: ["idle", HelpCircle],
  PASSED: ["good", Check], NOT_EVALUABLE: ["idle", HelpCircle], CONFIRMED: ["good", Check, "Audit confirmed"], CHALLENGED: ["bad", AlertTriangle, "Audit challenged"],
  COMPLETED: ["good", Check], SUCCEEDED: ["good", Check], FAILED: ["bad", X], CANCELLED: ["idle", CircleSlash], TIMED_OUT: ["bad", Clock],
  APPROVAL_REQUIRED: ["ask", Clock, "Needs approval"], REVIEW_REQUIRED: ["ask", Clock, "Needs review"], CHANGES_REQUESTED: ["warn", AlertTriangle], APPROVED: ["good", Check],
  PENDING: ["idle", Clock], CREATED: ["idle", Clock], QUEUED: ["live", Clock], EXTRACTED: ["good", Check, "In the paper"], INFERRED: ["warn", CircleDashed, "Inferred"],
  USER_SUPPLIED: ["live", Check, "Entered by hand"], MISSING: ["idle", CircleSlash, "Not stated"], AMBIGUOUS: ["warn", HelpCircle], CONFLICTING: ["bad", AlertTriangle],
  MATCH: ["good", Check, "Match"], MISMATCH: ["bad", X, "Mismatch"], PARTIAL: ["warn", CircleDashed, "Several values"], NOT_FOUND: ["idle", HelpCircle, "Not found in code"],
  CODE_ONLY: ["warn", AlertTriangle, "Only in code"], CLEAR: ["good", Check], WARNING: ["warn", AlertTriangle], DETECTED: ["bad", AlertTriangle], NOT_DETECTABLE: ["idle", HelpCircle, "Cannot be checked"],
  PAPER: ["good", Check, "Paper"], USER: ["live", Check, "Changed by you"], DEFAULT: ["warn", CircleDashed, "Assumed"],
  OPEN: ["good", Check, "Open license"], RESTRICTED: ["warn", Lock, "Restricted"], REVIEW: ["warn", AlertTriangle, "Read the license"], UNKNOWN: ["idle", HelpCircle, "License unknown"],
};
const running = new Set(["PROCESSING", "EXTRACTING", "VALIDATING", "PROVISIONING", "PREPARING", "RUNNING", "COLLECTING", "EVALUATING"]);
export const isRunning = (state: string) => running.has(state) || state === "QUEUED";

export function Status({ state, label, plain }: { state: string; label?: string; plain?: boolean }) {
  const [mood, Icon, text] = running.has(state) ? (["live", Loader2] as [Mood, LucideIcon, string?]) : (states[state] ?? ["idle", HelpCircle]);
  return (
    <span className={cx("inline-flex items-center gap-1.5 text-xs font-medium whitespace-nowrap", plain ? moods[mood].split(" ")[0] : cx("rounded-full border px-2.5 py-0.5", moods[mood]))}>
      <Icon size={13} aria-hidden className={running.has(state) ? "animate-spin" : ""} />
      {label ?? text ?? words(state)}
    </span>
  );
}

export function Tag({ children, tone }: { children: ReactNode; tone?: "coral" | "teal" | "amber" }) {
  const color = tone === "coral" ? "text-coral border-coral/35" : tone === "teal" ? "text-teal border-teal/35" : tone === "amber" ? "text-amber border-amber/40" : "text-mist border-line-strong";
  return <span className={cx("inline-flex items-center rounded border px-1.5 py-px text-2xs font-medium whitespace-nowrap", color)}>{children}</span>;
}

/* --- Notices and states --- */

export function Notice({ tone = "warn", title, children, action }: { tone?: Mood; title?: ReactNode; children?: ReactNode; action?: ReactNode }) {
  const Icon = tone === "good" ? Check : tone === "live" || tone === "idle" ? HelpCircle : AlertTriangle;
  return (
    <div role={tone === "bad" ? "alert" : "note"} className={cx("flex flex-wrap items-start gap-x-3 gap-y-2 rounded-md border px-4 py-3 text-[0.8125rem]", moods[tone])}>
      <Icon size={16} className="mt-0.5 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1 basis-60 text-ink">
        {title ? <p className="font-semibold">{title}</p> : null}
        {children ? <div className="text-mist">{children}</div> : null}
      </div>
      {action}
    </div>
  );
}

export function Empty({ title, children, action, icon: Icon = Inbox }: { title: string; children?: ReactNode; action?: ReactNode; icon?: LucideIcon }) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      <Icon size={26} className="mb-3 text-slate" aria-hidden />
      <p className="font-display text-base font-semibold">{title}</p>
      {children ? <div className="mt-1 max-w-[52ch] text-mist">{children}</div> : null}
      {action ? <div className="mt-4 flex flex-wrap justify-center gap-2">{action}</div> : null}
    </div>
  );
}

export function Failure({ error, retry }: { error: unknown; retry?: () => void }) {
  if (error instanceof ApiError && error.status === 403)
    return <Empty icon={Lock} title="Not available with your role">{error.message}</Empty>;
  const trace = error instanceof ApiError ? error.traceId : "";
  return (
    <div role="alert">
      <Empty icon={AlertTriangle} title="This could not be loaded" action={retry ? <Button small icon={RotateCw} onClick={retry}>Try again</Button> : null}>
        {message(error)}
        {trace ? <p className="mt-1 font-mono text-2xs text-slate">Trace {trace}</p> : null}
      </Empty>
    </div>
  );
}

export function Loading({ rows = 4, label = "Loading" }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-3 p-5">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton h-4" style={{ width: `${92 - ((i * 17) % 40)}%` }} />)}
    </div>
  );
}

type QueryLike<T> = { data: T | undefined; error: unknown; isPending: boolean; refetch: () => unknown };

/** Loading, failure and content of one request. Data already on screen stays there when a refresh fails. */
export function Load<T>({ query, children, rows }: { query: QueryLike<T>; children: (data: T) => ReactNode; rows?: number }) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.error) return <Failure error={query.error} retry={() => void query.refetch()} />;
  return <Loading rows={rows} />;
}

/* --- Forms --- */

const control = "w-full rounded-md border border-line-strong bg-nebula px-3 text-sm text-ink placeholder:text-slate transition-colors hover:border-coral/60 focus:border-coral focus:outline-none focus:ring-2 focus:ring-coral/40 disabled:opacity-50 aria-[invalid=true]:border-bad";

export function Field({ label, hint, error, children, className }:
  { label: ReactNode; hint?: ReactNode; error?: string; className?: string; children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: true }) => ReactNode }) {
  const id = useId();
  const described = [hint && `${id}-h`, error && `${id}-e`].filter(Boolean).join(" ") || undefined;
  return (
    <div className={cx("min-w-0", className)}>
      <label htmlFor={id} className="mb-1.5 block text-[0.8125rem] font-medium">{label}</label>
      {children({ id, "aria-describedby": described, "aria-invalid": error ? true : undefined })}
      {hint ? <p id={`${id}-h`} className="mt-1 text-xs text-slate">{hint}</p> : null}
      {error ? <p id={`${id}-e`} className="mt-1 text-xs text-bad">{error}</p> : null}
    </div>
  );
}
export const Input = (p: ComponentProps<"input">) => <input {...p} className={cx(control, "h-10", p.className)} />;
export const Textarea = (p: ComponentProps<"textarea">) => <textarea rows={3} {...p} className={cx(control, "py-2", p.className)} />;
export const Select = (p: ComponentProps<"select">) => <select {...p} className={cx(control, "h-10 pr-8", p.className)} />;

export function Checkbox({ label, hint, ...rest }: Omit<ComponentProps<"input">, "type"> & { label: ReactNode; hint?: ReactNode }) {
  return (
    <label className="flex items-start gap-2.5 text-[0.8125rem]">
      <input type="checkbox" {...rest} className="mt-0.5 size-4 shrink-0 accent-[var(--coral-fill)]" />
      <span><span className="font-medium">{label}</span>{hint ? <span className="block text-slate">{hint}</span> : null}</span>
    </label>
  );
}

/* --- Dialog, built on the native element for focus handling and Escape --- */

export function Dialog({ open, onClose, title, children, footer, wide, side }:
  { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean; side?: boolean | "left" }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      d.showModal();
      // The browser would focus the close button. A form starts at its first field.
      d.querySelector<HTMLElement>("[data-body] :is(input, select, textarea):not(:disabled)")?.focus();
    }
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} aria-labelledby={id} onClose={onClose} onClick={(e) => { if (e.target === ref.current) onClose(); }}
      className={cx("panel w-[calc(100vw-2rem)] bg-surface p-0 shadow-2xl", side === "left" ? "ml-0 h-dvh max-h-dvh max-w-xs rounded-l-none" : side ? "mr-0 h-dvh max-h-dvh max-w-xl rounded-r-none" : wide ? "max-w-3xl" : "max-w-lg")}>
      {open ? (
        <div className={cx("flex flex-col", side ? "h-full" : "max-h-[86dvh]")}>
          <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
            <h2 id={id} className="text-lg font-semibold">{title}</h2>
            <IconButton label="Close" icon={X} onClick={onClose} className="-my-1 -mr-2" />
          </header>
          <div data-body className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
          {footer ? <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3">{footer}</footer> : null}
        </div>
      ) : null}
    </dialog>
  );
}

/* --- Data display --- */

export function Table({ head, children, label, dense }: { head: (ReactNode | { text: ReactNode; right?: boolean })[]; children: ReactNode; label: string; dense?: boolean }) {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label={label}>
      <table className={cx("w-full text-left text-[0.8125rem] [&_td]:border-t [&_td]:border-line [&_td]:align-top", dense ? "[&_td]:px-3 [&_td]:py-1.5" : "[&_td]:px-3 [&_td]:py-2.5", "[&_td:first-child]:pl-5 [&_td:last-child]:pr-5 [&_th:first-child]:pl-5 [&_th:last-child]:pr-5")}>
        <thead>
          <tr>
            {head.map((h, i) => {
              const cell = h && typeof h === "object" && "text" in h ? h : { text: h as ReactNode, right: false };
              return <th key={i} scope="col" className={cx("px-3 py-2 text-xs font-medium whitespace-nowrap text-slate", cell.right && "text-right")}>{cell.text}</th>;
            })}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
export const Num = ({ children, className }: { children: ReactNode; className?: string }) => <td className={cx("tnum text-right font-mono text-[0.8125rem] whitespace-nowrap", className)}>{children}</td>;

export function Facts({ items, columns = 1 }: { items: [ReactNode, ReactNode][]; columns?: 1 | 2 }) {
  return (
    <dl className={cx("grid gap-x-8 text-[0.8125rem]", columns === 2 && "sm:grid-cols-2")}>
      {items.map(([k, v], i) => (
        <div key={i} className="flex items-baseline justify-between gap-4 border-b border-line py-2 last:border-0">
          <dt className="shrink-0 text-slate">{k}</dt>
          <dd className="min-w-0 text-right break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Digest({ value, length = 12 }: { value: string; length?: number }) {
  const [copied, setCopied] = useState(false);
  if (!value) return <span className="text-slate">—</span>;
  return (
    <button type="button" title={`${value}\nCopy`} aria-label={copied ? "copied" : `${value.replace("sha256:", "").slice(0, length)}, copy the full checksum`}
      onClick={() => void navigator.clipboard?.writeText(value).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1400); })}
      className="min-h-6 rounded font-mono text-xs text-mist hover:text-ink">
      {copied ? "copied" : value.replace("sha256:", "").slice(0, length)}
    </button>
  );
}

export function Code({ children, label, tall }: { children: string; label: string; tall?: boolean }) {
  return <pre tabIndex={0} aria-label={label} className={cx("overflow-auto rounded-md border border-line bg-void p-4 font-mono text-xs leading-relaxed text-mist", tall ? "max-h-[32rem]" : "max-h-72")}>{children || "Nothing was written."}</pre>;
}

export function Meter({ used, limit, label, format }: { used: number; limit: number; label: string; format: (n: number) => string }) {
  const share = limit > 0 ? Math.min(1, used / limit) : used > 0 ? 1 : 0;
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-3 text-[0.8125rem]">
        <span className="font-medium">{label}</span>
        <span className="tnum text-mist">{format(used)} of {format(limit)}</span>
      </div>
      <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={limit} aria-valuenow={used} className="h-2 overflow-hidden rounded-full bg-void">
        <div className={cx("h-full rounded-full", share >= 0.95 ? "bg-bad" : share >= 0.8 ? "bg-warn" : "bg-teal")} style={{ width: `${share * 100}%` }} />
      </div>
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, items, label }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode }[]; label: string }) {
  const move = (step: number) => {
    const next = items[(items.findIndex((i) => i.value === value) + step + items.length) % items.length];
    if (next) {
      onChange(next.value);
      document.getElementById(`tab-${label}-${next.value}`)?.focus();
    }
  };
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 overflow-x-auto border-b border-line"
      onKeyDown={(e) => { if (e.key === "ArrowRight") move(1); if (e.key === "ArrowLeft") move(-1); }}>
      {items.map((i) => (
        <button key={i.value} id={`tab-${label}-${i.value}`} type="button" role="tab" aria-selected={value === i.value} tabIndex={value === i.value ? 0 : -1} onClick={() => onChange(i.value)}
          className={cx("-mb-px border-b-2 px-3 py-2.5 text-[0.8125rem] font-medium whitespace-nowrap transition-colors", value === i.value ? "border-coral text-coral" : "border-transparent text-mist hover:text-ink")}>
          {i.label}
        </button>
      ))}
    </div>
  );
}

export const More = ({ href, children }: { href: string; children: ReactNode }) => (
  <Link href={href} className="link inline-flex items-center gap-1 text-[0.8125rem] font-medium whitespace-nowrap">{children}<ArrowRight size={14} aria-hidden /></Link>
);

/* --- Toasts --- */

type Toast = { id: number; tone: "good" | "bad"; text: string };
const ToastContext = createContext<(text: string, tone?: Toast["tone"]) => void>(() => undefined);
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const next = useRef(0);
  const push = useCallback((text: string, tone: Toast["tone"] = "good") => {
    next.current += 1;
    const id = next.current;
    setItems((all) => [...all.slice(-2), { id, tone, text }]);
    setTimeout(() => setItems((all) => all.filter((t) => t.id !== id)), tone === "bad" ? 8000 : 4000);
  }, []);
  const list = useMemo(() => items, [items]);
  return (
    <ToastContext value={push}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex flex-col items-end gap-2">
        {list.map((t) => (
          <div key={t.id} className="panel pointer-events-auto flex max-w-md items-start gap-2.5 bg-raised px-4 py-3 text-[0.8125rem] shadow-2xl">
            {t.tone === "good" ? <Check size={16} className="mt-0.5 shrink-0 text-good" aria-hidden /> : <AlertTriangle size={16} className="mt-0.5 shrink-0 text-bad" aria-hidden />}
            <span>{t.text}</span>
            <button type="button" aria-label="Dismiss" className="text-slate hover:text-ink" onClick={() => setItems((all) => all.filter((x) => x.id !== t.id))}><X size={15} /></button>
          </div>
        ))}
      </div>
    </ToastContext>
  );
}
