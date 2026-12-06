/**
 * A public page's address, as a screen may link it.
 *
 * Pages a search or a stranger's feed names reach the screen as text the server checked; the
 * screen that turns one into a link checks again, through this one door (News' answers and
 * fact-checks, Media's « Why watch it »).
 */

/**
 * A public page's address, when a browser may open it: a plain web address, holding no
 * credentials. The server keeps no other; the screen that links it checks again.
 */
export function openableUrl(url: string): string | null {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return null;
  }
  if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return null;
  return parsed.username || parsed.password ? null : parsed.href;
}
