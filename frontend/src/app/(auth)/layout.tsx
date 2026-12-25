import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/logo";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col px-5 py-8">
      <Link href="/" aria-label="ReplicaLab home" className="self-start"><Logo /></Link>
      <main className="my-auto py-10">{children}</main>
    </div>
  );
}
