import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "ReplicaLab", template: "%s · ReplicaLab" },
  description: "Turn published research into independently verifiable experiments.",
};
export const viewport: Viewport = { themeColor: [{ media: "(prefers-color-scheme: light)", color: "#f7f5f3" }, { color: "#0a0b11" }] };

// Runs before the first paint, so a stored light theme does not flash dark.
const theme = `try{if(localStorage.getItem("replicalab-theme")==="light")document.documentElement.dataset.theme="light"}catch(e){}`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: theme }} /></head>
      <body className="aurora min-h-dvh"><Providers>{children}</Providers></body>
    </html>
  );
}
