import { Activity, BookOpen, Building2, Car, Cog, Heart, Image as Picture, Languages, Leaf, Network, Wallet, type LucideIcon } from "lucide-react";
import { cx } from "./ui";

/** The picture of a project, chosen by the words in its field and title. */
const subjects: [RegExp, LucideIcon][] = [
  [/health|medic|cardi|clinic|bio|disease/i, Heart], [/language|translation|nlp|text|word/i, Languages], [/vision|image|object/i, Picture], [/manufactur|machine fail|mainten|engineer|industr/i, Cog],
  [/financ|credit|bank|econom/i, Wallet], [/climate|environment|agri|leaf|plant/i, Leaf], [/transport|traffic|vehicle/i, Car], [/hous|building|city/i, Building2], [/network|graph|deep/i, Network], [/signal|time series|sensor/i, Activity],
];

export function ProjectTile({ about, small }: { about: string; small?: boolean }) {
  const Icon = subjects.find(([rx]) => rx.test(about))?.[1] ?? BookOpen;
  return (
    <span aria-hidden className={cx("relative grid shrink-0 place-items-center overflow-hidden rounded-xl border border-coral/45 bg-[radial-gradient(circle_at_50%_40%,rgb(var(--glow)/0.42),rgb(var(--glow)/0.1)_70%)] text-coral shadow-[0_0_24px_-8px_rgb(var(--glow)/0.8)]", small ? "size-11" : "size-14 sm:size-[4.5rem]")}>
      <Icon strokeWidth={1.4} className={small ? "size-6" : "size-8 sm:size-10"} />
    </span>
  );
}
