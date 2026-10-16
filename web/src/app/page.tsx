import type { Metadata } from "next";
import Dashboard from "@/components/dashboard/Dashboard";

// The root layout's title template only reaches nested segments, so this page spells it out.
export const metadata: Metadata = { title: { absolute: "Dashboard - jcode Cloud" } };

export default function DashboardPage() {
  return <Dashboard />;
}
