/**
 * The keys of a skill, before the server is asked (ADR-327 amendment 2026-12-04).
 *
 * The rules of a name, a host and a header are the server's — they are the
 * egress proxy's — so this module holds no copy of them. What it decides is
 * what a person can see for themselves, which key a save would replace, and
 * how the server's own refusals are read: each of these is a sentence the
 * screen shows, or a request it does not send.
 */

import { describe, it, expect } from 'vitest';

import { ApiError } from '@/lib/api-client';

import {
  blankSkillKeyForm,
  canKeepAnother,
  replacesAKey,
  skillKeyPath,
  skillKeyProblem,
  skillKeyRefusal,
  skillKeysPath,
  type SkillKeyForm,
  type SkillKeysListing,
} from '../skill-keys';

const BOUNDS = { value_min_chars: 8, value_max_chars: 32 };

function form(over: Partial<SkillKeyForm> = {}): SkillKeyForm {
  return {
    name: 'NOTION_API_KEY',
    value: 'sk-live-0123456789',
    host: 'api.notion.com',
    header_name: 'Authorization',
    ...over,
  };
}

function listing(names: string[], maxKeys = 3): SkillKeysListing {
  return {
    keys: names.map(name => ({
      name,
      host: 'api.notion.com',
      header_name: 'Authorization',
      value_hint: '',
      updated_at: '2026-12-04T09:00:00Z',
    })),
    max_keys: maxKeys,
    name_max_chars: 64,
    value_min_chars: BOUNDS.value_min_chars,
    value_max_chars: BOUNDS.value_max_chars,
    default_header: 'Authorization',
    network_available: true,
  };
}

/** An API failure as `api-client` throws it: the server's detail under `data`. */
function refused(detail: unknown): ApiError {
  return new ApiError('refused', 422, { detail });
}

describe('the routes of a scope', () => {
  it('names the scope, then the key in it', () => {
    expect(skillKeysPath({ kind: 'skill', id: 's-1' })).toBe('/skills/s-1/keys');
    expect(skillKeysPath({ kind: 'plugin', id: 'p-1' })).toBe('/plugins/p-1/keys');
    expect(skillKeyPath({ kind: 'skill', id: 's-1' }, 'A_KEY')).toBe('/skills/s-1/keys/A_KEY');
    expect(skillKeyPath({ kind: 'plugin', id: 'p-1' }, 'NOTION_API_KEY')).toBe(
      '/plugins/p-1/keys/NOTION_API_KEY'
    );
  });

  it('never lets a typed name become another route', () => {
    // The name is validated by the server; until then it is one path segment.
    expect(skillKeyPath({ kind: 'skill', id: 's-1' }, '../../admin')).toBe(
      '/skills/s-1/keys/..%2F..%2Fadmin'
    );
  });
});

describe('skillKeyProblem', () => {
  it('lets a complete key through', () => {
    expect(skillKeyProblem(form(), BOUNDS)).toBeNull();
  });

  it('names the first field a person left empty', () => {
    expect(skillKeyProblem(form({ name: '  ', value: '' }), BOUNDS)).toEqual({
      field: 'name',
      reason: 'empty',
    });
    expect(skillKeyProblem(form({ value: '   ' }), BOUNDS)).toEqual({
      field: 'value',
      reason: 'empty',
    });
    expect(skillKeyProblem(form({ host: '' }), BOUNDS)).toEqual({ field: 'host', reason: 'empty' });
    expect(skillKeyProblem(form({ header_name: ' ' }), BOUNDS)).toEqual({
      field: 'header_name',
      reason: 'empty',
    });
  });

  it('holds the key to the bounds the server published, blanks around it aside', () => {
    expect(skillKeyProblem(form({ value: ' short ' }), BOUNDS)).toEqual({
      field: 'value',
      reason: 'too_short',
    });
    expect(skillKeyProblem(form({ value: 'x'.repeat(33) }), BOUNDS)).toEqual({
      field: 'value',
      reason: 'too_long',
    });
    expect(skillKeyProblem(form({ value: ` ${'x'.repeat(32)} ` }), BOUNDS)).toBeNull();
  });

  it.each(['https://api.notion.com', 'api.notion.com/v1', 'api.notion.com:443', 'api notion'])(
    'says a pasted address is not a host: %s',
    host => {
      expect(skillKeyProblem(form({ host }), BOUNDS)).toEqual({
        field: 'host',
        reason: 'malformed',
      });
    }
  );
});

describe('skillKeyRefusal', () => {
  it('reads the field and the reason the server named', () => {
    expect(skillKeyRefusal(refused({ type: 'skill_key_name_reserved' }))).toEqual({
      field: 'name',
      reason: 'reserved',
    });
    // A field whose own name holds an underscore is not cut in the wrong place.
    expect(skillKeyRefusal(refused({ type: 'skill_key_header_name_malformed' }))).toEqual({
      field: 'header_name',
      reason: 'malformed',
    });
    expect(skillKeyRefusal(refused({ type: 'skill_key_value_too_short' }))).toEqual({
      field: 'value',
      reason: 'too_short',
    });
  });

  it('reads the cap with its figure, and an instance that keeps no key', () => {
    expect(
      skillKeyRefusal(refused({ type: 'skill_keys_limit_reached', ctx: { max_keys: 10 } }))
    ).toEqual({ limit: 10 });
    expect(skillKeyRefusal(refused({ type: 'skill_keys_disabled' }))).toEqual({ disabled: true });
  });

  it('reads the skills switched off as the act closed, not as a failure nobody named', () => {
    // What the capability guard answers (`feature_switches/guard.py`): a 403, coded.
    const closed = new ApiError('Forbidden', 403, {
      detail: { error: 'x', error_code: 'capability_disabled', capability: 'skills' },
    });
    expect(skillKeyRefusal(closed)).toEqual({ disabled: true });
  });

  it('names nothing for a failure the server did not name', () => {
    for (const failure of [
      null,
      new Error('offline'),
      new ApiError('HTTP 500', 500, null),
      refused('Internal error'),
      refused({ type: 'something_else' }),
      // A field named with nothing said of it is no refusal the screen can tell.
      refused({ type: 'skill_key_name_' }),
      // FastAPI's own validation answers a LIST: the form says it could not save.
      refused([{ type: 'missing', loc: ['body', 'host'], msg: 'Field required' }]),
    ]) {
      expect(skillKeyRefusal(failure)).toBeNull();
    }
  });
});

describe('what a save does to the list', () => {
  it('replaces the key of a name already kept, blanks around it aside', () => {
    const kept = listing(['NOTION_API_KEY']);
    expect(replacesAKey(kept, ' NOTION_API_KEY ')).toBe(true);
    expect(replacesAKey(kept, 'NOTION_API')).toBe(false);
  });

  it('keeps another name only under the cap', () => {
    expect(canKeepAnother(listing(['A_KEY', 'B_KEY'], 3))).toBe(true);
    expect(canKeepAnother(listing(['A_KEY', 'B_KEY', 'C_KEY'], 3))).toBe(false);
  });

  it('starts a new key on the header most services read', () => {
    expect(blankSkillKeyForm('Authorization')).toEqual({
      name: '',
      value: '',
      host: '',
      header_name: 'Authorization',
    });
  });
});
