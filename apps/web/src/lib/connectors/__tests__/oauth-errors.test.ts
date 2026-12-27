// @vitest-environment node
/**
 * A connector authorization that failed is said by its cause.
 *
 * The API closes a failed journey on the settings page with a code. The page names the
 * codes it has a sentence for and says « an error occurred » for the rest — so a refusal
 * the server gained and the page was never told about reads as a breakdown. The refusals
 * of LIA's own mailbox are read from the server's own enum: one added there reddens here.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import en from '../../../../locales/en/translation.json';
import {
  CONNECTOR_OAUTH_ERRORS,
  EXISTING_MAIL_UNACKNOWLEDGED,
  connectorOAuthErrorKey,
} from '../oauth-errors';

/** The values of the server's `ConnectionRefusal`, read from its source. */
function serverRefusals(): string[] {
  const source = readFileSync(
    join(process.cwd(), '..', 'api', 'src', 'domains', 'connectors', 'lia_mailbox_connection.py'),
    'utf-8'
  );
  const body = /class ConnectionRefusal\(StrEnum\):([\s\S]*?)\nclass /.exec(source)?.[1] ?? '';
  return [...body.matchAll(/^ {4}[A-Z_]+ = "(\w+)"$/gm)].map(match => match[1]);
}

describe('connector authorization errors', () => {
  it('names a refusal it has a sentence for, and says « default » for the rest', () => {
    expect(connectorOAuthErrorKey('same_account')).toBe(
      'settings.connectors.oauth_errors.same_account'
    );
    expect(connectorOAuthErrorKey('something_new')).toBe(
      'settings.connectors.oauth_errors.default'
    );
  });

  it('has a sentence for every refusal of LIA’s own mailbox', () => {
    const refusals = serverRefusals();

    // The walk read the enum: it did not pass on an empty list.
    expect(refusals.length).toBeGreaterThanOrEqual(8);
    expect(refusals).toContain('owner_sending_identity');
    // Two are answered otherwise: the mailbox that already holds mail opens a confirmation,
    // and a changed account shares the grouped journeys' sentence.
    const said = refusals.filter(
      code => code !== EXISTING_MAIL_UNACKNOWLEDGED && code !== 'account_mismatch'
    );
    for (const code of said) {
      expect(CONNECTOR_OAUTH_ERRORS, code).toContain(code);
    }
  });

  it('holds a sentence in the locale for every code it names', () => {
    const sentences: Record<string, string> = en.settings.connectors.oauth_errors;

    for (const code of [...CONNECTOR_OAUTH_ERRORS, 'default']) {
      expect(sentences[code], code).toBeTruthy();
    }
  });
});
