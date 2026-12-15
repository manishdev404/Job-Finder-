import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Job Apply History" };

export default function HistoryLayout({ children }: { children: ReactNode }) {
  return children;
}
