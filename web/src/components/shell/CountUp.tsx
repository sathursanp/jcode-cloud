"use client";

import { useEffect, useState } from "react";

export interface CountUpProps {
  value: number;
  duration?: number;
  locale?: string;
  formatOptions?: Intl.NumberFormatOptions;
  className?: string;
}

export function CountUp({ value, duration = 900, locale, formatOptions, className = "" }: CountUpProps) {
  const [count, setCount] = useState(value);
  const formatter = new Intl.NumberFormat(locale, formatOptions);

  useEffect(() => {
    let frame = 0;
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const finish = () => {
      cancelAnimationFrame(frame);
      setCount(value);
    };
    if (reducedMotion.matches || duration <= 0) {
      finish();
      return;
    }

    const started = performance.now();
    const tick = (now: number) => {
      const progress = Math.min((now - started) / duration, 1);
      setCount(value * (1 - (1 - progress) ** 4));
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    const onMotionPreferenceChange = (event: MediaQueryListEvent) => {
      if (event.matches) finish();
    };
    reducedMotion.addEventListener("change", onMotionPreferenceChange);

    return () => {
      cancelAnimationFrame(frame);
      reducedMotion.removeEventListener("change", onMotionPreferenceChange);
    };
  }, [duration, value]);

  return <span className={`count-up${className ? ` ${className}` : ""}`} aria-label={formatter.format(value)}>{formatter.format(count)}</span>;
}
