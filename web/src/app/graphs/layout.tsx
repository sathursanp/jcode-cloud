import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Graphs" };

export default function GraphsLayout({ children }: Readonly<{ children: ReactNode }>) {
  return children;
}
