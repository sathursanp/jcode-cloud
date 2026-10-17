/**
 * Returns the in-app path to go to after login. Anything that could leave the app (absolute URLs, protocol-relative
 * `//host` paths, backslash tricks) or loop back to the login page falls back to the dashboard.
 */
export function safeNextPath(value: string | null | undefined): string {
  if (!value || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) return "/";
  if (value === "/login" || value.startsWith("/login?") || value.startsWith("/login/")) return "/";
  return value;
}
