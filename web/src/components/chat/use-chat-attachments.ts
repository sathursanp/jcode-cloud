"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type SessionAttachment } from "@/lib/api";
import { randomId } from "@/lib/random-id";
import { attachmentLimitError, uploadPendingAttachments, type DraftAttachment } from "./attachments";

export function useChatAttachments(sessionId: string | null) {
  // Session-scoped drafts also survive navigation between lead and worker sessions.
  const queues = useRef(new Map<string, DraftAttachment[]>());
  const uploading = useRef(new Set<string>());
  // Render reads a snapshot of the refs; `changed` publishes a new one after each mutation.
  const [snapshot, setSnapshot] = useState(() => ({ queues: new Map<string, DraftAttachment[]>(), uploading: new Set<string>() }));
  const changed = useCallback(() => {
    setSnapshot({ queues: new Map(queues.current), uploading: new Set(uploading.current) });
  }, []);
  const [sentBySession, setSentBySession] = useState<Record<string, SessionAttachment[]>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const setError = useCallback((sid: string, error: string) => setErrors((current) => ({ ...current, [sid]: error })), []);

  const refresh = useCallback((sid: string, signal?: AbortSignal) => api.sessionAttachments(sid, signal).then((response) => {
    if (signal?.aborted) return;
    setSentBySession((current) => ({ ...current, [sid]: response.attachments }));
    setError(sid, "");
  }, (reason: unknown) => {
    if (!signal?.aborted) setError(sid, reason instanceof Error ? reason.message : "Unable to load session files");
  }), [setError]);

  useEffect(() => {
    if (!sessionId) return;
    const controller = new AbortController();
    void refresh(sessionId, controller.signal);
    return () => controller.abort();
  }, [sessionId, refresh]);

  const upload = useCallback(async (sid: string) => {
    if (uploading.current.has(sid)) return;
    uploading.current.add(sid);
    setError(sid, "");
    changed();
    try {
      await uploadPendingAttachments(queues.current.get(sid) ?? [], (file) => api.uploadAttachment(sid, file), changed);
    } finally {
      uploading.current.delete(sid);
      changed();
    }
  }, [changed, setError]);

  const addFiles = useCallback(async (files: File[]) => {
    if (!sessionId || !files.length) return;
    if (uploading.current.has(sessionId)) {
      setError(sessionId, "Wait for the current uploads before adding more files.");
      return;
    }
    const queue = queues.current.get(sessionId) ?? [];
    const error = attachmentLimitError([...queue.map((item) => ({ size: item.uploaded?.size ?? item.file.size, type: item.uploaded?.mime_type ?? item.file.type })), ...files]);
    if (error) { setError(sessionId, error); return; }
    queues.current.set(sessionId, [...queue, ...files.map((file): DraftAttachment => ({ localId: randomId(), file, state: "uploading" }))]);
    changed();
    await upload(sessionId);
  }, [changed, sessionId, setError, upload]);

  const remove = (localId: string) => {
    if (!sessionId || uploading.current.has(sessionId)) return;
    queues.current.set(sessionId, (queues.current.get(sessionId) ?? []).filter((item) => item.localId !== localId));
    setError(sessionId, "");
    changed();
    // Removed pending uploads are abandoned, not sent. The store expires them after 24h.
  };

  const markSent = (sid: string, items: DraftAttachment[]) => {
    const sent = items.flatMap((item) => item.uploaded ? [{ ...item.uploaded, state: "sent" as const }] : []);
    setSentBySession((current) => ({ ...current, [sid]: [...(current[sid] ?? []).filter((item) => !sent.some((file) => file.id === item.id)), ...sent] }));
    const sentLocalIds = new Set(items.map((item) => item.localId));
    queues.current.set(sid, (queues.current.get(sid) ?? []).filter((item) => !sentLocalIds.has(item.localId)));
    setError(sid, "");
    changed();
  };

  const deleteSent = async (id: string) => {
    if (!sessionId) return;
    const file = (sentBySession[sessionId] ?? []).find((item) => item.id === id);
    if (!file || !window.confirm(`Delete ${file.name} from this session? This permanently removes the stored file.`)) return;
    try {
      await api.deleteAttachment(sessionId, id);
      setSentBySession((current) => ({ ...current, [sessionId]: (current[sessionId] ?? []).filter((item) => item.id !== id) }));
      setError(sessionId, "");
    } catch (reason) { setError(sessionId, reason instanceof Error ? reason.message : "Unable to delete file"); }
  };

  return {
    attachments: sessionId ? snapshot.queues.get(sessionId) ?? [] : [],
    sentAttachments: sessionId ? sentBySession[sessionId] ?? [] : [],
    error: sessionId ? errors[sessionId] ?? "" : "",
    isUploading: Boolean(sessionId && snapshot.uploading.has(sessionId)),
    addFiles,
    remove,
    retry: () => sessionId ? upload(sessionId) : Promise.resolve(),
    refresh: () => sessionId ? refresh(sessionId) : Promise.resolve(),
    markSent,
    deleteSent,
  };
}
