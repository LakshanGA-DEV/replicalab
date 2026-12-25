"use client";

import { GitBranch } from "lucide-react";
import { Library } from "@/components/library";

export default function Repositories() {
  return <Library kind="repositories" title="Repositories" note="Code snapshots pinned to one commit, over all your projects." icon={GitBranch} warning="Differences from the paper" empty="No repositories yet" />;
}
