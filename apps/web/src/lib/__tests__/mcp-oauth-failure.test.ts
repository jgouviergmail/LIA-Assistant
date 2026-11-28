/**
 * What an OAuth authorization that could not start tells the person.
 *
 * The API names each reason with a code (`detail.code`); the page states it in the
 * person's language. Until 2026-11-18 the toast printed whatever the `catch` received:
 * one English sentence from the API, or — in production, where a proxy replaced the
 * answer — the browser's own « Failed to fetch ».
 */

import { createInstance, type TFunction } from 'i18next';
import { beforeAll, describe, expect, it } from 'vitest';

import { ApiError } from '../api-client';
import { MCP_OAUTH_FAILURES, mcpOAuthFailureMessage } from '../mcp-oauth-failure';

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

function refusal(code: string, status = 424): ApiError {
  return new ApiError('Request failed', status, { detail: { code } });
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

describe('mcpOAuthFailureMessage', () => {
  it.each(MCP_OAUTH_FAILURES)('states the reason « %s » in its own sentence', failure => {
    const message = mcpOAuthFailureMessage(refusal(`mcp_oauth_${failure}`), t);

    expect(message).toBe(en.settings.mcp.oauth_failures[failure]);
    expect(message).not.toBe(en.settings.mcp.oauth_error);
  });

  it('gives every reason a sentence of its own', () => {
    const sentences = MCP_OAUTH_FAILURES.map(failure =>
      mcpOAuthFailureMessage(refusal(`mcp_oauth_${failure}`), t)
    );

    expect(new Set(sentences).size).toBe(MCP_OAUTH_FAILURES.length);
  });

  it('never shows the text a failed request carries, only the generic failure', () => {
    const generic = en.settings.mcp.oauth_error;

    // A network failure: the browser's own English sentence is not for the person.
    expect(mcpOAuthFailureMessage(new TypeError('Failed to fetch'), t)).toBe(generic);
    // A failure the flow did not name, and a code this page does not know.
    expect(mcpOAuthFailureMessage(refusal('mcp_oauth_failed', 500), t)).toBe(generic);
    expect(mcpOAuthFailureMessage(refusal('mcp_oauth_reason_from_the_future'), t)).toBe(generic);
    // A code of another door is not this one's to translate.
    expect(mcpOAuthFailureMessage(refusal('skill_library_unreachable'), t)).toBe(generic);
    expect(mcpOAuthFailureMessage(new ApiError('Server said no', 500, { detail: 'raw' }), t)).toBe(
      generic
    );
  });
});

describe('MCP OAuth translations', () => {
  it.each(Object.keys(LOCALES) as (keyof typeof LOCALES)[])(
    '%s words every reason and names both hosts of a redirection',
    locale => {
      const missing: string[] = [];
      for (const failure of MCP_OAUTH_FAILURES) {
        const value = lookup(LOCALES[locale], `settings.mcp.oauth_failures.${failure}`);
        // A sentence, not a label: ten characters is short even in Chinese.
        if (typeof value !== 'string' || value.trim().length < 10)
          missing.push(`oauth_failures.${failure}`);
      }
      const redirection = lookup(LOCALES[locale], 'settings.mcp.oauth_redirection');
      for (const name of ['asked', 'contacted'])
        if (typeof redirection !== 'string' || !redirection.includes(`{{${name}}}`))
          missing.push(`oauth_redirection {{${name}}}`);

      expect(missing).toEqual([]);
    }
  );

  it('quotes the two hosts in the sentence the card shows', () => {
    const sentence = t('settings.mcp.oauth_redirection', {
      asked: 'vendor.example',
      contacted: 'www.vendor.example',
    });

    expect(sentence).toContain('vendor.example');
    expect(sentence).toContain('www.vendor.example');
  });
});
