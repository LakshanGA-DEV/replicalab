import { EXAMPLE } from "@/lib/example";
import { percent } from "@/lib/format";

const lines = [
  ["The data were split ", "80/20", " into training and"],
  ["test sets, ", "stratified by class", "."],
  ["Our model is a ", "random forest", " with"],
  ["", "200", " trees and a maximum depth of "],
] as const;
const threads = [
  { y: 92, name: "split", used: "test 20%" },
  { y: 142, name: "stratify", used: "by class" },
  { y: 192, name: "model", used: "random forest" },
  { y: 242, name: "trees", used: "200" },
];

/** Values leave the paper (coral), become a configuration, and return as measurements (turquoise). */
export function PaperToExperiment() {
  const [low, high] = [0.86, 0.98];
  const x = (v: number) => 34 + ((v - low) / (high - low)) * 236;
  return (
    <figure>
      <svg viewBox="0 0 1040 330" role="img" className="h-auto w-full min-w-[46rem]"
        aria-label="Values from a paper become an experiment configuration, and the measured results are compared with the published ones">
        <defs>
          <linearGradient id="thread" x1="0" x2="1"><stop offset="0" stopColor="var(--coral)" /><stop offset="0.5" stopColor="var(--amber)" /><stop offset="1" stopColor="var(--amber)" /></linearGradient>
          <linearGradient id="thread2" gradientUnits="userSpaceOnUse" x1="648" x2="720" y1="0" y2="0"><stop offset="0" stopColor="var(--amber)" /><stop offset="1" stopColor="var(--teal)" /></linearGradient>
          <filter id="soft" filterUnits="userSpaceOnUse" x="0" y="0" width="1040" height="330"><feGaussianBlur stdDeviation="5" /></filter>
        </defs>
        <g fontFamily="Georgia, 'Times New Roman', serif">
          <rect x="6" y="22" width="286" height="286" rx="4" fill="#f7f4ee" transform="rotate(-1.2 150 160)" />
          <g transform="rotate(-1.2 150 160)" fill="#2b2536" fontSize="13">
            <text x="28" y="54" fontSize="14.5" fontWeight="700">3 Methods</text>
            {lines.map(([a, b, c], i) => (
              <text key={i} x="28" y={97 + i * 50} xmlSpace="preserve">
                {a}<tspan fontWeight="700" fill="#b32a21" textDecoration="underline">{b}</tspan>{c}
              </text>
            ))}
            {[118, 168, 218, 268, 286].map((y) => <rect key={y} x="28" y={y - 2} width={y === 286 ? 120 : 238} height="4" rx="2" fill="#2b2536" opacity="0.13" />)}
          </g>
        </g>
        {threads.map((t, i) => {
          const d = `M294 ${t.y}C360 ${t.y} 380 ${t.y + 6} 436 ${t.y + 6}`;
          return (
            <g key={t.name} fill="none" stroke="url(#thread)" strokeLinecap="round">
              <path d={d} strokeWidth="5" opacity="0.5" filter="url(#soft)" />
              <path d={d} strokeWidth="1.8" pathLength={1} strokeDasharray="1" strokeDashoffset="1" style={{ animation: `travel 900ms ${200 + i * 160}ms cubic-bezier(.22,1,.36,1) forwards` }} />
              <circle cx="294" cy={t.y} r="3" fill="var(--coral)" stroke="none" />
            </g>
          );
        })}
        <rect x="436" y="50" width="212" height="232" rx="12" fill="var(--surface)" stroke="var(--amber)" />
        <text x="456" y="78" fill="var(--mist)" fontSize="11.5" fontFamily="var(--font-mono)">experiment.config</text>
        {threads.map((t) => (
          <g key={t.name} fontFamily="var(--font-mono)" fontSize="13">
            <text x="456" y={t.y + 11} fill="var(--slate)">{t.name}</text>
            <text x="630" y={t.y + 11} textAnchor="end" fill="var(--ink)">{t.used}</text>
          </g>
        ))}
        <path d="M648 166C680 166 690 166 720 166" stroke="url(#thread2)" strokeWidth="5" opacity="0.5" filter="url(#soft)" fill="none" />
        <path d="M648 166h72" stroke="url(#thread2)" strokeWidth="1.8" fill="none" pathLength={1} strokeDasharray="1" strokeDashoffset="1" style={{ animation: "travel 700ms 1050ms cubic-bezier(.22,1,.36,1) forwards" }} />
        <g transform="translate(720 36)">
          <rect width="314" height="260" rx="10" fill="var(--surface)" stroke="var(--teal)" strokeOpacity="0.6" />
          <g fontFamily="var(--font-sans)" fontSize="11.5" fill="var(--ink)">
            <text x="20" y="28" fontWeight="600" fontSize="13">Published and reproduced</text>
            {EXAMPLE.metrics.map((m, i) => {
              const y = 66 + i * 58;
              return (
                <g key={m.label}>
                  <text x="20" y={y - 12} fill="var(--mist)">{m.label}</text>
                  <text x="294" y={y - 12} textAnchor="end" fontWeight="600">{percent(m.reproduced)}</text>
                  <rect x={x(m.published - EXAMPLE.tolerance)} y={y - 4} width={x(m.published + EXAMPLE.tolerance) - x(m.published - EXAMPLE.tolerance)} height="16" fill="var(--band)" />
                  <line x1="20" x2="294" y1={y + 4} y2={y + 4} stroke="var(--axis)" />
                  <line x1={x(m.published)} x2={x(m.published)} y1={y - 6} y2={y + 14} stroke="var(--coral)" strokeWidth="2.5" />
                  <circle cx={x(m.reproduced)} cy={y + 4} r="5" fill="var(--teal)" stroke="var(--surface)" strokeWidth="1.5" />
                </g>
              );
            })}
            <g transform="translate(20 240)" fill="var(--mist)">
              <line x1="4" x2="4" y1="-9" y2="3" stroke="var(--coral)" strokeWidth="2.5" /><text x="12">published</text>
              <circle cx="86" cy="-3" r="4.5" fill="var(--teal)" /><text x="96">reproduced</text>
              <rect x="170" y="-10" width="14" height="13" fill="var(--band)" /><text x="190">tolerance</text>
            </g>
          </g>
        </g>
      </svg>
    </figure>
  );
}
