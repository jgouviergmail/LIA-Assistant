/**
 * Composio as the page reads it (ADR-413): a refusal is said by its code in the
 * person's language, a logo is drawn from the vendor's one host only, and a Connect
 * Link's return lands as one notice naming the toolkit.
 */

import { createInstance, type TFunction } from 'i18next';
import { beforeAll, describe, expect, it } from 'vitest';

import { ApiError } from '../api-client';
import {
  COMPOSIO_REFUSALS,
  COMPOSIO_RETURN_RESULTS,
  composioFailureMessage,
  composioLogo,
  composioReturnNotice,
} from '../composio';

import en from '../../../locales/en/translation.json';
import fr from '../../../locales/fr/translation.json';
import de from '../../../locales/de/translation.json';
import es from '../../../locales/es/translation.json';
import it_ from '../../../locales/it/translation.json';
import zh from '../../../locales/zh/translation.json';

const LOCALES = { en, fr, de, es, it: it_, zh } as const;

let t: TFunction;

beforeAll(async () => {
  const i18n = createInstance();
  await i18n.init({
    lng: 'en',
    interpolation: { escapeValue: false },
    resources: { en: { translation: en } },
  });
  t = i18n.t;
});

function refusal(code: string, status = 409): ApiError {
  return new ApiError('Request failed', status, { detail: { error_code: code } });
}

function lookup(catalogue: unknown, path: string): unknown {
  return path
    .split('.')
    .reduce<unknown>(
      (node, part) =>
        typeof node === 'object' && node !== null ? Reflect.get(node, part) : undefined,
      catalogue
    );
}

const ERRORS = en.settings.mcp.composio.errors;

describe('composioFailureMessage', () => {
  it.each(COMPOSIO_REFUSALS)('says « %s » in its own sentence', code => {
    const message = composioFailureMessage(refusal(code), t);

    expect(message).toBe(lookup(ERRORS, code.toLowerCase()));
    expect(message).not.toBe(ERRORS.generic);
  });

  it('says any other failure generically, never in the words it carries', () => {
    expect(composioFailureMessage(new Error('Failed to fetch'), t)).toBe(ERRORS.generic);
    expect(composioFailureMessage(refusal('CAPABILITY_DISABLED', 403), t)).toBe(ERRORS.generic);
    expect(composioFailureMessage(null, t)).toBe(ERRORS.generic);
  });

  it.each(Object.keys(LOCALES) as (keyof typeof LOCALES)[])(
    'words every refusal in %s',
    language => {
      for (const code of [...COMPOSIO_REFUSALS.map(c => c.toLowerCase()), 'generic']) {
        const sentence = lookup(LOCALES[language].settings.mcp.composio.errors, code);
        expect(typeof sentence === 'string' && sentence.trim().length > 0, code).toBe(true);
      }
    }
  );
});

describe('composioLogo', () => {
  it('keeps a logo on the vendor host over https', () => {
    expect(composioLogo('https://logos.composio.dev/api/gmail')).toBe(
      'https://logos.composio.dev/api/gmail'
    );
  });

  it.each([
    'http://logos.composio.dev/api/gmail',
    'https://evil.example/api/gmail',
    'https://logos.composio.dev.evil.example/x',
    'javascript:alert(1)',
    'not a url',
    '',
    null,
    undefined,
  ])('draws no logo from %s', url => {
    expect(composioLogo(url)).toBeNull();
  });
});

describe('composioReturnNotice', () => {
  const params = (values: Record<string, string>) => new URLSearchParams(values);

  it('says nothing when the URL carries no return', () => {
    expect(composioReturnNotice(params({ section: 'mcp-servers' }))).toBeNull();
    expect(composioReturnNotice(params({ composio: 'forged' }))).toBeNull();
  });

  it.each([
    ['connected', 'success'],
    ['pending', 'info'],
    ['failed', 'error'],
  ] as const)('says a %s return as %s, naming its toolkit', (result, kind) => {
    const notice = composioReturnNotice(params({ composio: result, toolkit: 'gmail' }));

    expect(notice).toEqual({
      kind,
      key: `settings.mcp.composio.return.${result}`,
      toolkit: 'gmail',
    });
    expect(t(notice!.key, { toolkit: notice!.toolkit })).toContain('gmail');
  });

  it('words a return that names no toolkit without one', () => {
    const notice = composioReturnNotice(params({ composio: 'failed' }));

    expect(notice?.key).toBe('settings.mcp.composio.return.failed_unnamed');
  });

  it.each(Object.keys(LOCALES) as (keyof typeof LOCALES)[])(
    'words every return in %s, named and unnamed',
    language => {
      for (const result of COMPOSIO_RETURN_RESULTS) {
        for (const key of [result, `${result}_unnamed`]) {
          const sentence = lookup(LOCALES[language].settings.mcp.composio.return, key);
          expect(typeof sentence === 'string' && sentence.trim().length > 0, key).toBe(true);
        }
      }
    }
  );
});
