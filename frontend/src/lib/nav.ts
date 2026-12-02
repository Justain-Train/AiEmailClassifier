/**
 * Whether a sidebar link is the current view. Links can carry a query (e.g. /emails?phishing=yes),
 * so this compares the path and the link's own query keys; "All emails" is active only when none
 * of the shortcut filters is set.
 */
const SHORTCUT_KEYS = ["phishing", "status", "label"];

export function isNavActive(to: string, pathname: string, search: string): boolean {
  const [path = "", query = ""] = to.split("?");
  if (path !== pathname) return false;
  const want = new URLSearchParams(query);
  const have = new URLSearchParams(search);
  if ([...want.keys()].length === 0) return SHORTCUT_KEYS.every((k) => !have.has(k));
  for (const [k, v] of want) if (have.get(k) !== v) return false;
  return true;
}
