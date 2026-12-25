"use client";

import { Database } from "lucide-react";
import { Library } from "@/components/library";

export default function Datasets() {
  return <Library kind="datasets" title="Datasets" note="Every stored version, over all your projects." icon={Database} warning="Leakage warnings" empty="No datasets yet" />;
}
