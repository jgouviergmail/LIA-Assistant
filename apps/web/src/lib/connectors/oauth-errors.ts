/**
 * What a failed connector authorization says on the settings page.
 *
 * The API closes the journey with `?connector_error=<code>`. A code named here has a
 * sentence of its own (`settings.connectors.oauth_errors.<code>`); any other reads
 * « an error occurred ». The refusals of LIA's own mailbox are the server's
 * `ConnectionRefusal` (`connectors/lia_mailbox_connection.py`): `oauth-errors.test.ts`
 * reads that enum, so a refusal added there cannot stay unsaid here.
 */

/** The codes a sentence names. */
export const CONNECTOR_OAUTH_ERRORS: readonly string[] = [
  'invalid_state',
  'connector_disabled',
  'code_exchange_failed',
  // LIA's own mailbox: why the Google account authorised may not be it.
  'owner_address_unverified',
  'same_account',
  'already_connected_mailbox',
  'owner_sending_identity',
  'scopes_denied',
  'in_use_by_another_instance',
  // The person's own services, authorised on the account that is LIA's mailbox.
  'assistant_account',
];

/**
 * The mailbox authorised already holds e-mails: not an error to say but a question to
 * ask — the mailbox's card asks it (`stores/liaMailboxStore.ts`).
 */
export const EXISTING_MAIL_UNACKNOWLEDGED = 'existing_mail_unacknowledged';

/**
 * The translation key of a connector authorization error.
 *
 * @param error - The code the API returned.
 * @returns The key of its sentence, or of the default one.
 */
export function connectorOAuthErrorKey(error: string): string {
  return `settings.connectors.oauth_errors.${
    CONNECTOR_OAUTH_ERRORS.includes(error) ? error : 'default'
  }`;
}
