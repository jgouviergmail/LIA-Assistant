/**
 * The API error envelope — and the reason this module exists.
 *
 * Both HTTP clients throw an error that carries the parsed body on `.data`.
 * For a long time the call sites read `err.response?.data?.detail` instead —
 * the axios shape, from a dependency this app dropped. That optional chain
 * never resolved, so **every** backend message was silently replaced by a
 * generic fallback: an admin saw "Erreur lors de la création du modèle"
 * instead of "model already exists", and a refused connector preference lost
 * the field error explaining why.
 *
 * These tests drive the real error classes, never a hand-written stand-in, so
 * a change to either client's shape breaks here rather than in production. The
 * ratchet that stops the axios shape from reappearing anywhere in `src/` lives
 * in `src/__tests__/source-ratchets.guard.test.ts`.
 */

import { describe, it, expect } from 'vitest';

import { ApiError, ApiStepUpError } from '@/lib/api-client';
import {
  getApiCommandErrorCode,
  getApiErrorCode,
  getApiErrorDetail,
  getApiErrorFields,
  getApiErrorStatus,
  refusalSentence,
} from '@/lib/api-error';

/** Envelope FastAPI puts on the wire for a `BaseAPIException` with a str detail. */
function apiErrorWithDetail(detail: unknown, status = 422): ApiError {
  return new ApiError('irrelevant', status, { detail });
}

describe('getApiErrorDetail — string detail', () => {
  it('returns the detail a real ApiError carries', () => {
    expect(getApiErrorDetail(apiErrorWithDetail('Model already exists', 409))).toBe(
      'Model already exists'
    );
  });

  it('trims surrounding whitespace', () => {
    expect(getApiErrorDetail(apiErrorWithDetail('  spaced  '))).toBe('spaced');
  });

  it('treats a blank detail as absent so the caller keeps its translated fallback', () => {
    expect(getApiErrorDetail(apiErrorWithDetail('   '))).toBeUndefined();
    expect(getApiErrorDetail(apiErrorWithDetail(''))).toBeUndefined();
  });
});

describe('getApiErrorDetail — ConnectorValidationError envelope', () => {
  // apps/api/src/core/exceptions.py::ConnectorValidationError overrides
  // `self.detail` with {"errors": [{"field": ..., "message": ...}]}.
  it('joins the field messages of a connector validation 422', () => {
    const detail = {
      errors: [
        { field: 'preferences', message: 'unknown calendar' },
        { field: 'preferences', message: 'try again' },
      ],
    };
    expect(getApiErrorDetail(apiErrorWithDetail(detail))).toBe('unknown calendar, try again');
  });

  it('returns undefined when the errors list is empty', () => {
    expect(getApiErrorDetail(apiErrorWithDetail({ errors: [] }))).toBeUndefined();
  });

  it('skips entries that carry no usable message', () => {
    const detail = { errors: [{ field: 'a' }, { field: 'b', message: '  ' }, 'plain text'] };
    expect(getApiErrorDetail(apiErrorWithDetail(detail))).toBe('plain text');
  });

  it('ignores a dict detail that has no errors list', () => {
    expect(getApiErrorDetail(apiErrorWithDetail({ code: 'x' }))).toBeUndefined();
  });
});

describe('getApiErrorDetail — Pydantic / StructuredValidationError envelope', () => {
  // FastAPI's own 422 (and `StructuredValidationError`) put a LIST on `detail`,
  // each entry keyed `msg`, not `message`.
  it('joins the msg of each validation entry', () => {
    const detail = [
      { type: 'greater_than', loc: ['body', 'max_tokens'], msg: 'must be > 0' },
      { type: 'missing', loc: ['body', 'model_name'], msg: 'field required' },
    ];
    expect(getApiErrorDetail(apiErrorWithDetail(detail))).toBe('must be > 0, field required');
  });

  it('returns undefined for an empty list', () => {
    expect(getApiErrorDetail(apiErrorWithDetail([]))).toBeUndefined();
  });
});

describe('getApiErrorDetail — failures that carry nothing usable', () => {
  it('returns undefined for a plain Error (network failure, thrown by fetch)', () => {
    expect(getApiErrorDetail(new Error('Failed to fetch'))).toBeUndefined();
  });

  it('returns undefined for an ApiError with no body at all', () => {
    expect(getApiErrorDetail(new ApiError('Unauthorized', 401))).toBeUndefined();
  });

  it('returns undefined when the body is raw text (an HTML error page)', () => {
    // api-client keeps a non-JSON body as a string; surfacing it would print
    // markup at the user.
    expect(
      getApiErrorDetail(new ApiError('HTTP 502', 502, '<html>bad gateway</html>'))
    ).toBeUndefined();
  });

  it('returns undefined for a step-up challenge with no detail', () => {
    expect(getApiErrorDetail(new ApiStepUpError())).toBeUndefined();
  });

  it.each([[null], [undefined], ['a string'], [42]])('returns undefined for %o', value => {
    expect(getApiErrorDetail(value)).toBeUndefined();
  });
});

describe('error-class contract the extractor depends on', () => {
  it('ApiError exposes the parsed body on .data and never on .response', () => {
    const error = new ApiError('boom', 400, { detail: 'why' });
    expect(error.data).toEqual({ detail: 'why' });
    expect('response' in error).toBe(false);
  });

  it('ApiStepUpError exposes the same .data field', () => {
    const error = new ApiStepUpError({ detail: 'step up' });
    expect(error.data).toEqual({ detail: 'step up' });
    expect('response' in error).toBe(false);
  });

  it('ServerApiError (Server Actions) carries the body on .data too', async () => {
    // Imported lazily: the module pulls `next/headers`, which only the server
    // bundle normally resolves.
    const { ServerApiError } = await import('@/lib/api-server');
    const error = new ServerApiError('boom', 409, { detail: 'conflict' });
    expect(error.data).toEqual({ detail: 'conflict' });
    expect('response' in error).toBe(false);
    expect(getApiErrorDetail(error)).toBe('conflict');
  });
});

describe('getApiErrorDetail — a coded refusal carrying its sentence', () => {
  it('reads detail.message beside the code (live mode, ADR-299)', () => {
    const error = apiErrorWithDetail(
      { code: 'connector_missing', message: 'Activate a Live connector first.' },
      409
    );
    expect(getApiErrorDetail(error)).toBe('Activate a Live connector first.');
  });

  it('answers nothing for a code with no sentence', () => {
    expect(getApiErrorDetail(apiErrorWithDetail({ code: 'x' }, 409))).toBeUndefined();
  });
});

describe('getApiErrorCode — a refusal that names itself', () => {
  it('reads the stable code a coded 409 carries', () => {
    expect(getApiErrorCode(apiErrorWithDetail({ code: 'drive_folder_nested' }, 409))).toBe(
      'drive_folder_nested'
    );
  });

  it('is undefined for a string detail, a list, an empty code or a non-error', () => {
    expect(getApiErrorCode(apiErrorWithDetail('plain', 409))).toBeUndefined();
    expect(getApiErrorCode(apiErrorWithDetail([{ msg: 'x' }], 422))).toBeUndefined();
    expect(getApiErrorCode(apiErrorWithDetail({ code: '' }, 409))).toBeUndefined();
    expect(getApiErrorCode(new Error('network'))).toBeUndefined();
    expect(getApiErrorCode(undefined)).toBeUndefined();
  });
});

describe('getApiErrorFields — the facts beside a code', () => {
  it('hands back the bound a coded refusal publishes', () => {
    const fields = getApiErrorFields(
      apiErrorWithDetail({ code: 'radio_timer_too_long', max_minutes: 240 }, 422)
    );
    expect(fields).toEqual({ code: 'radio_timer_too_long', max_minutes: 240 });
  });

  it('is undefined wherever the code is (a refusal that is not coded has no facts)', () => {
    expect(getApiErrorFields(apiErrorWithDetail({ max_minutes: 240 }, 422))).toBeUndefined();
    expect(getApiErrorFields(apiErrorWithDetail({ code: '  ' }, 422))).toBeUndefined();
    expect(getApiErrorFields(apiErrorWithDetail('plain', 409))).toBeUndefined();
    expect(getApiErrorFields(new Error('network'))).toBeUndefined();
  });
});

describe('refusalSentence — the server words for a refusal, the caller sentence otherwise', () => {
  it('reads the translated sentence of a ceiling (409) or a switch (403)', () => {
    expect(refusalSentence(apiErrorWithDetail('Limite atteinte', 409), 'fallback')).toBe(
      'Limite atteinte'
    );
    expect(refusalSentence(apiErrorWithDetail('Fonction coupée', 403), 'fallback')).toBe(
      'Fonction coupée'
    );
  });

  it('keeps the caller sentence for any other failure, detail or not', () => {
    // A 404's or a 500's detail is an English fallback nobody should read.
    expect(refusalSentence(apiErrorWithDetail('Not found', 404), 'fallback')).toBe('fallback');
    expect(refusalSentence(apiErrorWithDetail('boom', 500), 'fallback')).toBe('fallback');
    expect(refusalSentence(new Error('network'), 'fallback')).toBe('fallback');
  });

  it('keeps the caller sentence when a 409 carries no readable detail', () => {
    expect(refusalSentence(apiErrorWithDetail('   ', 409), 'fallback')).toBe('fallback');
  });
});

describe('getApiErrorStatus — the status a refusal carries', () => {
  it('reads it from a real ApiError, and from nothing else', () => {
    expect(getApiErrorStatus(apiErrorWithDetail('slow down', 429))).toBe(429);
    expect(getApiErrorStatus(new Error('offline'))).toBeUndefined();
    expect(getApiErrorStatus(undefined)).toBeUndefined();
  });
});

describe('getApiCommandErrorCode', () => {
  it('reads the code of a refusal written in the command envelope', () => {
    const refusal = apiErrorWithDetail({ error_code: 'training_revision_conflict' }, 409);
    expect(getApiCommandErrorCode(refusal)).toBe('training_revision_conflict');
    // The two envelopes are two families: neither reader answers for the other.
    expect(getApiErrorCode(refusal)).toBeUndefined();
    expect(
      getApiCommandErrorCode(apiErrorWithDetail({ code: 'provider_refused' }))
    ).toBeUndefined();
  });

  it.each([
    ['a plain string detail', apiErrorWithDetail('Conflict', 409)],
    ['a blank code', apiErrorWithDetail({ error_code: '  ' }, 409)],
    ['a code that is not text', apiErrorWithDetail({ error_code: 409 }, 409)],
    ['a validation list', apiErrorWithDetail([{ loc: ['body'], msg: 'Field required' }])],
    ['a transport failure', new TypeError('fetch failed')],
    ['nothing', null],
  ])('names no code for %s', (_label, error) => {
    expect(getApiCommandErrorCode(error)).toBeUndefined();
  });
});
