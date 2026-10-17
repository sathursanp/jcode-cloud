/** Sends the browser to the login page, keeping the current location as `next`. Does nothing during SSR. */
export function redirectToLogin(): void {
  if (typeof window === "undefined") return;
  const { pathname, search } = window.location;
  if (pathname === "/login" || pathname.startsWith("/login/")) return;
  window.location.replace(`/login?next=${encodeURIComponent(`${pathname}${search}`)}`);
}
