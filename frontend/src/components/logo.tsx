/** Two traces, published and reproduced, that meet. */
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden>
      <rect x="1" y="1" width="30" height="30" rx="8" stroke="var(--violet)" strokeWidth="1.5" />
      <path d="M6 9.5c5 0 6.5 6.5 11.5 6.5H26" stroke="var(--orange)" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M6 22.5c5 0 6.5-6.5 11.5-6.5" stroke="var(--blue)" strokeWidth="2.4" strokeLinecap="round" />
      <circle cx="26" cy="16" r="2.6" fill="var(--violet)" />
    </svg>
  );
}
export const Logo = () => (
  <span className="inline-flex items-center gap-2.5 font-display text-lg font-semibold tracking-tight"><Mark />ReplicaLab</span>
);
