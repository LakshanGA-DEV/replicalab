"use client";

import { Button } from "@/components/ui";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <main className="mx-auto grid min-h-[70dvh] max-w-md content-center gap-4 px-5"><h1 className="text-2xl font-semibold tracking-tight">This page stopped working</h1><p className="text-mist">Your data is not affected. Try again, or go back.</p>{error.digest ? <p className="font-mono text-xs text-slate">{error.digest}</p> : null}<div><Button tone="primary" onClick={reset}>Try again</Button></div></main>;
}
