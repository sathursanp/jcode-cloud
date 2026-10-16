import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Brain" };

export default function BrainLayout({ children }: Readonly<{ children: ReactNode }>) {
  return children;
}
