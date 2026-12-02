/** Make a URL non-clickable and visibly inert: hxxps://example[.]com (DASHBOARD.md §3.3). */
export function defang(url: string): string {
  return url.replace(/^http(s?):\/\//i, (_m, s: string) => `hxxp${s}://`).replace(/\./g, "[.]");
}
