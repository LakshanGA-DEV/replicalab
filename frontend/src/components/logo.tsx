import { useId } from "react";

/** A cube with an open side: the inside of a study, looked at again. */
export function Mark({ size = 28 }: { size?: number }) {
  const id = useId(); // A hidden copy of the logo must not hold the only gradient.
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden strokeLinejoin="round" strokeLinecap="round">
      <defs><linearGradient id={id} x1="4" y1="2" x2="28" y2="30" gradientUnits="userSpaceOnUse"><stop stopColor="var(--amber)" /><stop offset="0.5" stopColor="var(--coral)" /><stop offset="1" stopColor="var(--coral)" /></linearGradient></defs>
      <path d="M16 2.5 28 9.3v13.4L16 29.5 4 22.7V9.3Z" stroke={`url(#${id})`} strokeWidth="2.3" />
      <path d="M4.6 9.7 16 16.2l11.4-6.5M16 16.2V29" stroke={`url(#${id})`} strokeWidth="2.3" />
    </svg>
  );
}
export const Logo = ({ line, size = 32 }: { line?: boolean; size?: number }) => (
  <span className="inline-flex items-center gap-3">
    <Mark size={size} />
    <span className="min-w-0"><span className="block font-brand text-lg leading-tight font-semibold tracking-tight">ReplicaLab</span>{line ? <span aria-hidden className="block text-2xs leading-tight text-mist">Reproducible AI Research</span> : null}</span>
  </span>
);
