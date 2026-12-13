/**
 * The job line under a relationship's name (owner request 2026-12-11): « Organisation – Poste »,
 * either half alone when only one is stored, nothing at all when neither is.
 */

import { describe, expect, it } from 'vitest';

import { contactJobLine } from '../job-line';

describe('contactJobLine', () => {
  it('reads the organization first, then the job title', () => {
    expect(contactJobLine('Acme', 'Directeur commercial')).toBe('Acme – Directeur commercial');
  });

  it('keeps the one half the address book holds', () => {
    expect(contactJobLine('Acme', null)).toBe('Acme');
    expect(contactJobLine(null, 'Architecte')).toBe('Architecte');
  });

  it('says nothing when neither is stored, blanks included', () => {
    expect(contactJobLine(null, null)).toBeNull();
    expect(contactJobLine(undefined, undefined)).toBeNull();
    expect(contactJobLine('  ', '\t')).toBeNull();
  });

  it('trims what the provider stored around each half', () => {
    expect(contactJobLine('  Acme ', ' Directrice  ')).toBe('Acme – Directrice');
  });
});
