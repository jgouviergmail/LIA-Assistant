/**
 * The name the tour greets the person by.
 *
 * The account holds ONE string, typed in the order the sign-up form asks for
 * (« Jean Dupont », `auth.full_name_placeholder`): its first word is the name
 * to say. An account that typed its family name first is greeted by it — the
 * limit of a field that holds one string. A name the account does not hold is
 * not guessed: the greeting then carries none.
 *
 * @param fullName - The account's name, as it was typed.
 * @returns Its first word, or null when there is none.
 */
export function firstNameOf(fullName: string | null | undefined): string | null {
  const [first] = (fullName ?? '').trim().split(/\s+/u);
  return first || null;
}
