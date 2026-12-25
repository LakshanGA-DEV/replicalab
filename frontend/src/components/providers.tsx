"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { ApiError } from "@/lib/api";
import { ToastProvider } from "./ui";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 5_000,
            // Only outages are worth another try. A refusal stays a refusal.
            retry: (n, e) => n < 2 && e instanceof ApiError && (e.status === 0 || e.status >= 502),
          },
        },
      }),
  );
  return <QueryClientProvider client={client}><ToastProvider>{children}</ToastProvider></QueryClientProvider>;
}

export function setTheme(theme: "dark" | "light") {
  if (theme === "light") document.documentElement.dataset.theme = "light";
  else delete document.documentElement.dataset.theme;
  try {
    localStorage.setItem("replicalab-theme", theme);
  } catch {
    // Storage can be blocked. The choice is also saved with the account.
  }
}
