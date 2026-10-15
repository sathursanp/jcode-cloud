import type { Metadata } from "next";
import { ChatWorkspace } from "@/components/chat/ChatWorkspace";
import "@/components/chat/chat.css";

export const metadata: Metadata = { title: "Chat" };

export default function ChatPage() {
  return <ChatWorkspace />;
}
