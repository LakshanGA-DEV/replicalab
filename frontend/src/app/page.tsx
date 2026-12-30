import { ArrowRight, BookOpen, BoxSelect, ClipboardCheck, Database, GitBranch, Layers, LockKeyhole } from "lucide-react";
import Link from "next/link";
import { PaperToExperiment } from "@/components/landing-visual";
import { Logo } from "@/components/logo";
import { LinkButton, Status } from "@/components/ui";
import { EXAMPLE } from "@/lib/example";
import { difference, percent } from "@/lib/format";

const REPOSITORY = "https://github.com/LakshanGA-DEV/replicalab";

const steps = [
  ["Read the paper", "Upload a PDF or give a DOI or arXiv link. Every value is stored with the sentence and page it came from.", BookOpen, "coral"],
  ["Check the methodology", "Missing, inferred and contradictory details are marked as such. You correct them, and every version is kept.", Layers, "amber"],
  ["Attach data and code", "Datasets are checked for leakage. Repositories are pinned to one commit and compared with the paper line by line.", Database, "teal"],
  ["Fix the criteria", "You choose metrics and tolerances. The protocol is locked before the first run starts.", LockKeyhole, "amber"],
  ["Run in a sandbox", "Approved experiments run in containers without network access, once for every seed.", BoxSelect, "teal"],
  ["Compare and audit", "Metrics are recomputed from saved predictions. A second check starts again from the files.", ClipboardCheck, "coral"],
] as const;

const outcomes = [
  ["REPRODUCED", "Every required metric is within the tolerance, and the method matches the paper."],
  ["PARTIALLY_REPRODUCED", "Some findings hold, or the paper leaves a required detail open."],
  ["NOT_REPRODUCED", "A valid experiment ran and missed the criteria."],
  ["BLOCKED", "Data, code or infrastructure was not available. This says nothing about the paper."],
  ["INCONCLUSIVE", "The evidence does not support a conclusion either way."],
] as const;

const color = { coral: "border-coral/50 bg-coral/10 text-coral", amber: "border-amber/50 bg-amber/10 text-amber", teal: "border-teal/50 bg-teal/10 text-teal" };

export default function Landing() {
  return (
    <div className="mx-auto max-w-6xl px-5 sm:px-8 lg:py-6">
      <div aria-hidden className="frame" />
      <header className="flex h-16 items-center justify-between gap-4">
        <Logo line size={34} />
        <nav aria-label="Main" className="flex items-center gap-1 sm:gap-2">
          <LinkButton href="/login" tone="ghost" small>Sign in</LinkButton>
          <LinkButton href="/register" tone="primary" small className="max-[380px]:hidden">Create account</LinkButton>
        </nav>
      </header>
      <main>
        <section className="pt-14 pb-10 sm:pt-20">
          <h1 className="max-w-[21ch] text-[2.4rem] leading-[1.06] font-semibold tracking-[-0.025em] sm:text-6xl">Turn published research into independently verifiable experiments</h1>
          <p className="mt-5 max-w-[56ch] text-base text-mist sm:text-lg">
            ReplicaLab rebuilds the experiment behind a machine-learning paper, runs it in a sandbox and shows how close the results come, with the evidence for every step.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <LinkButton href="/register" tone="primary">Start a reproduction<ArrowRight size={16} aria-hidden /></LinkButton>
            <LinkButton href="#example">See an example</LinkButton>
          </div>
        </section>
        <div tabIndex={0} role="region" aria-label="How a paper becomes an experiment" className="-mx-5 overflow-x-auto px-5 pb-4 sm:mx-0 sm:px-0"><PaperToExperiment /></div>
        <p className="text-xs text-slate">The figure shows the synthetic demonstration study that ships with ReplicaLab.</p>

        <section aria-labelledby="how" className="py-20">
          <h2 id="how" className="text-3xl font-semibold tracking-tight">From a PDF to a decision you can defend</h2>
          <ol className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {steps.map(([title, text, Icon, tone], i) => (
              <li key={title} className="panel p-5">
                <span className="mb-3.5 flex items-center gap-3 text-xs text-slate"><span className={`grid size-9 place-items-center rounded-lg border ${color[tone]}`}><Icon size={18} aria-hidden /></span>Step {i + 1}</span>
                <h3 className="text-lg font-semibold">{title}</h3>
                <p className="mt-1.5 text-mist">{text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section id="example" aria-labelledby="ex" className="panel warm scroll-mt-6 grid gap-8 p-6 sm:p-9 lg:grid-cols-[1fr_1.15fr]">
          <div>
            <h2 id="ex" className="text-2xl font-semibold tracking-tight">A complete example</h2>
            <p className="mt-3 text-mist">
              A synthetic study trains a random forest to predict pump failure. ReplicaLab read the paper, rebuilt the model and ran it {EXAMPLE.runs} times with new seeds. All three metrics
              stayed within the two percentage points that were fixed beforehand.
            </p>
            <p className="mt-3 text-mist">The paper and data are artificial. The runs and the numbers are real, and you can repeat them in your own account.</p>
            <div className="mt-5"><Status state="REPRODUCED" /></div>
          </div>
          <div tabIndex={0} role="region" aria-label="Example results" className="plot tile overflow-x-auto p-5">
            <table className="tnum w-full text-sm">
              <caption className="pb-3 text-left font-semibold">Published and reproduced results</caption>
              <thead><tr className="text-left text-xs text-mist"><th className="py-1.5 font-medium">Metric</th><th className="text-right font-medium">Published</th><th className="text-right font-medium">Reproduced</th><th className="text-right font-medium">Difference</th></tr></thead>
              <tbody>
                {EXAMPLE.metrics.map((m) => (
                  <tr key={m.label} className="border-t border-line"><td className="py-2.5">{m.label}</td><td className="text-right text-coral">{percent(m.published)}</td><td className="text-right text-teal">{percent(m.reproduced)}</td><td className="text-right">{difference(m.reproduced - m.published, true)}</td></tr>
                ))}
              </tbody>
            </table>
            <p className="mt-3 text-xs text-mist">pp: percentage points. Mean of {EXAMPLE.runs} runs. Tolerance ±2 pp.</p>
          </div>
        </section>

        <section aria-labelledby="out" className="grid gap-10 py-20 lg:grid-cols-[0.8fr_1.2fr]">
          <div>
            <h2 id="out" className="text-3xl font-semibold tracking-tight">Five honest outcomes</h2>
            <p className="mt-3 max-w-[46ch] text-mist">Not every paper can be reproduced, and a failed run is not proof that a paper is wrong. The decision follows written rules, never the opinion of a language model.</p>
          </div>
          <dl>
            {outcomes.map(([state, text]) => (
              <div key={state} className="grid gap-2 border-t border-line py-4 sm:grid-cols-[13rem_1fr] sm:items-baseline"><dt><Status state={state} /></dt><dd className="text-mist">{text}</dd></div>
            ))}
          </dl>
        </section>

        <section className="mb-16 flex flex-wrap items-center justify-between gap-6 border-t border-line-strong pt-10">
          <h2 className="max-w-[24ch] text-2xl font-semibold tracking-tight">Try it with the demonstration study, then bring your own paper</h2>
          <LinkButton href="/register" tone="primary">Create an account<ArrowRight size={16} aria-hidden /></LinkButton>
        </section>
      </main>
      <footer className="flex flex-wrap items-center justify-between gap-4 border-t border-line py-8 text-[0.8125rem] text-slate">
        <span>ReplicaLab documents reproduction attempts. It does not certify research.</span>
        <nav aria-label="Footer" className="flex flex-wrap gap-5">
          <a className="link inline-flex items-center gap-1.5" href={REPOSITORY}><GitBranch size={14} aria-hidden />Source code</a>
          <a className="link" href={`${REPOSITORY}/blob/main/docs/VERIFICATION_PROTOCOL.md`}>Verification rules</a>
          <a className="link" href={`${REPOSITORY}/blob/main/docs/SECURITY_THREAT_MODEL.md`}>Security model</a>
          <a className="link" href="/landing.html">Showcase</a>
          <Link className="link" href="/login">Sign in</Link>
        </nav>
      </footer>
    </div>
  );
}
