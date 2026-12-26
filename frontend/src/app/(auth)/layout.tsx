import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/logo";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col px-5 py-8 lg:py-12">
      <div aria-hidden className="frame" />
      <Link href="/" className="self-start"><Logo line size={36} /><span className="sr-only">home</span></Link>
      <main className="my-auto py-10"><div className="panel warm p-6 sm:p-8">{children}</div></main>
    </div>
  );
}
