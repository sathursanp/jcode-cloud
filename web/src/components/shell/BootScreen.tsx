"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

const SLOW_AFTER_MS = 8000;
const FIRST_RETRY_MS = 1000;
const MAX_RETRY_MS = 5000;
const FADE_MS = 320;

type Phase = "waiting" | "leaving" | "gone";

// Covers the app until the API's health check first answers, then fades out for good.
// Later outages are left to each page's own error states.
export default function BootScreen() {
  const [phase, setPhase] = useState<Phase>("waiting");
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let fadeTimer: ReturnType<typeof setTimeout> | undefined;
    const slowTimer = setTimeout(() => setSlow(true), SLOW_AFTER_MS);

    const check = async (delay: number) => {
      try {
        await api.health();
        if (cancelled) return;
        clearTimeout(slowTimer);
        const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        if (reduceMotion) {
          setPhase("gone");
          return;
        }
        setPhase("leaving");
        fadeTimer = setTimeout(() => setPhase("gone"), FADE_MS);
      } catch {
        if (cancelled) return;
        retryTimer = setTimeout(() => void check(Math.min(delay * 2, MAX_RETRY_MS)), delay);
      }
    };
    void check(FIRST_RETRY_MS);

    return () => {
      cancelled = true;
      clearTimeout(slowTimer);
      clearTimeout(retryTimer);
      clearTimeout(fadeTimer);
    };
  }, []);

  if (phase === "gone") return null;

  return (
    <div className="boot-screen" role="status" aria-label="Connecting to jcode Cloud" data-leaving={phase === "leaving"}>
      <svg className="boot-screen__mark" viewBox="0 0 1024 1024" aria-hidden="true">
        <polyline className="accent" points="282,410 412,525 282,640" fill="none" strokeWidth="84" strokeLinecap="round" strokeLinejoin="round" />
        <path className="stem" d="M712 420 V690 Q712 806 596 806 H560" fill="none" strokeWidth="96" strokeLinecap="round" strokeLinejoin="round" />
        <circle className="dot" cx="712" cy="272" r="58" />
      </svg>
      {slow && <p className="boot-screen__status">Waiting for the jcode API…</p>}
    </div>
  );
}
