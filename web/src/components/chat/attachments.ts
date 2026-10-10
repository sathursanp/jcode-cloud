import type { SessionAttachment } from "@/lib/api";

export type DraftAttachment = {
  localId: string;
  file: File;
  state: "uploading" | "ready" | "error";
  uploaded?: SessionAttachment;
  error?: string;
};

const MIB = 1024 * 1024;

export function splitAttachmentContent(content: string) {
  const marker = "Attached files (private local paths):\n";
  const offset = content.lastIndexOf(marker);
  if (offset < 0) return { content, ids: [] as string[], references: "" };
  const references = content.slice(offset);
  const ids = [...references.matchAll(/\n  Path: [^\n]*\/(attachment_[a-f0-9]{32})\.file(?:\.[a-z0-9]{1,16})?(?=\n|$)/g)].map((match) => match[1]);
  return ids.length ? { content: content.slice(0, offset).trimEnd(), ids, references } : { content, ids, references: "" };
}

export function attachmentLimitError(files: Array<{ size: number; type: string }>): string {
  if (files.length > 10) return "A message can contain at most 10 files.";
  if (files.some((file) => file.size > 25 * MIB)) return "Each file must be at most 25 MiB.";
  if (files.reduce((total, file) => total + file.size, 0) > 100 * MIB) return "Files must total no more than 100 MiB per message.";
  const images = files.filter((file) => file.type.startsWith("image/"));
  if (images.some((file) => file.size > 4 * MIB)) return "Each image must be at most 4 MiB.";
  if (images.length > 8) return "A message can contain at most 8 images.";
  if (images.reduce((total, file) => total + file.size, 0) > 12 * MIB) return "Images must total no more than 12 MiB per message.";
  return "";
}

/** Successful IDs are never uploaded again, including after a different file fails. */
export async function uploadPendingAttachments(
  items: DraftAttachment[],
  upload: (file: File) => Promise<SessionAttachment>,
  changed: () => void,
) {
  for (const item of items) {
    if (item.uploaded) continue;
    item.state = "uploading";
    item.error = undefined;
    changed();
    try {
      item.uploaded = await upload(item.file);
      item.state = "ready";
    } catch (reason) {
      item.state = "error";
      item.error = reason instanceof Error ? reason.message : "Upload failed";
    }
    changed();
  }
}

/** All-or-nothing gate. No message request can be made with a partial ID list. */
export function readyAttachmentIds(items: DraftAttachment[]): string[] {
  if (items.some((item) => item.state !== "ready" || !item.uploaded)) {
    throw new Error("Message held. Retry failed uploads or remove those files before sending. Your draft and attachments are preserved.");
  }
  const error = attachmentLimitError(items.map((item) => ({ size: item.uploaded!.size, type: item.uploaded!.mime_type })));
  if (error) throw new Error(error);
  return items.map((item) => item.uploaded!.id);
}
