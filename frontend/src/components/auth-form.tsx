"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { api, ApiError, message, type S } from "@/lib/api";
import { useSend } from "@/lib/hooks";
import { setTheme } from "./providers";
import { Button, Field, Input, Notice } from "./ui";

/** Only paths inside the application, so a link cannot send people elsewhere after sign-in. */
const inside = (next: string | null) => (next && /^\/app(\/|$|\?)/.test(next) ? next : "/app");

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const next = inside(useSearchParams().get("next"));
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const register = mode === "register";
  const send = useSend(
    () => api<S<"MeOut">>(`/auth/${mode}`, { json: register ? form : { email: form.email, password: form.password } }),
    { quiet: true, then: (me) => { setTheme(me.user.theme === "light" ? "light" : "dark"); router.push(next); } },
  );
  const failed = send.error instanceof ApiError ? send.error : null;
  const bad = (field: string) => ((failed?.details as { field?: string } | null)?.field === field ? failed?.message : undefined);
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  return (
    <>
      <h1 className="text-3xl font-semibold tracking-tight">{register ? "Create your account" : "Sign in"}</h1>
      <p className="mt-2 text-mist">{register ? "You get your own lab. Projects stay private until you invite someone." : "Continue with your reproductions."}</p>
      <form className="mt-7 space-y-4" onSubmit={(e: FormEvent) => { e.preventDefault(); send.mutate(); }}>
        {register ? <Field label="Name">{(p) => <Input {...p} required autoComplete="name" maxLength={120} value={form.name} onChange={set("name")} />}</Field> : null}
        <Field label="Email" error={bad("email")}>{(p) => <Input {...p} required type="email" autoComplete="email" value={form.email} onChange={set("email")} />}</Field>
        <Field label="Password" hint={register ? "At least 10 characters." : undefined} error={bad("password")}>
          {(p) => <Input {...p} required type="password" minLength={register ? 10 : 1} maxLength={200} autoComplete={register ? "new-password" : "current-password"} value={form.password} onChange={set("password")} />}
        </Field>
        {send.error && !bad("email") && !bad("password") ? <Notice tone="bad">{message(send.error)}</Notice> : null}
        <Button type="submit" tone="primary" busy={send.isPending} className="w-full">{register ? "Create account" : "Sign in"}</Button>
      </form>
      <p className="mt-6 text-mist">
        {register ? "Already have an account? " : "New here? "}
        <Link className="link font-medium" href={register ? "/login" : "/register"}>{register ? "Sign in" : "Create an account"}</Link>
      </p>
    </>
  );
}
