/**
 * The job line of a relationship's contact (owner request 2026-12-11).
 *
 * ONE spelling for every place the CRM says what a person does — under the name on a card,
 * under it in the detail's header, first on the address-book sheet: « Organisation – Poste »,
 * in the owner's order, with the typographic dash of a separator. Either half alone when the
 * address book holds only one; nothing at all when it holds neither, never a placeholder.
 */

/** Between the organization and the job title. */
const SEPARATOR = ' – ';

/**
 * The job line, or null when the address book holds no part of it.
 *
 * @param organization - The organization the address book names.
 * @param occupation - The job title it holds.
 * @returns « Organisation – Poste », one half alone, or null.
 */
export function contactJobLine(
  organization: string | null | undefined,
  occupation: string | null | undefined
): string | null {
  const parts = [organization, occupation]
    .map(part => part?.trim() ?? '')
    .filter(part => part.length > 0);
  return parts.length > 0 ? parts.join(SEPARATOR) : null;
}
