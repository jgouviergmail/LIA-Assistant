/**
 * The address a link points at, as people type it — the one reading for every surface that makes
 * a link of words: the mail composer (ADR-369), Rédaction's Word documents (owner request
 * 2026-12-03).
 *
 * A web address keeps its scheme, and one typed without gets the web's; an e-mail address becomes
 * a `mailto:`. Any other scheme — a script, a data URL, a file — is no address anybody should
 * follow: refused.
 */

const OWN_SCHEME = /^[a-z][a-z0-9+.-]*:/i;
const FOLLOWABLE = /^(https?|mailto):/i;

/**
 * @param typed - A link's address as people type it.
 * @returns The address, a scheme added where none was typed; null when nobody should follow it.
 */
export function linkOf(typed: string): string | null {
  const address = typed.trim();
  if (!address) return null;
  if (OWN_SCHEME.test(address)) return FOLLOWABLE.test(address) ? address : null;
  return address.includes('@') ? `mailto:${address}` : `https://${address}`;
}
