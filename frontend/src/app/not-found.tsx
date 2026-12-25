import { Logo } from "@/components/logo";
import { LinkButton } from "@/components/ui";

export default function NotFound() {
  return <main className="mx-auto grid min-h-dvh max-w-md content-center gap-4 px-5"><Logo /><h1 className="text-3xl font-semibold tracking-tight">This page does not exist</h1><p className="text-mist">The address may be wrong, or the project was deleted.</p><div><LinkButton href="/app" tone="primary">Go to your lab</LinkButton></div></main>;
}
