/**
 * What Rédaction opens, read ONE way by every door that offers a copy (owner request 2026-12-03):
 * its import's own formats, Word where the instance offers it, nothing where it is not offered.
 */
import { describe, expect, it } from 'vitest';

import { writingExtensions, writingOpens } from '../availability';

const TEXT_ONLY = { features: { writing_enabled: true } };
const WITH_WORD = { features: { writing_enabled: true, writing_docx_enabled: true } };

describe('writingExtensions', () => {
  it('takes plain text and Markdown, and Word where the instance offers it', () => {
    expect(writingExtensions(TEXT_ONLY)).toEqual(['.txt', '.md', '.markdown']);
    expect(writingExtensions(WITH_WORD)).toEqual(['.txt', '.md', '.markdown', '.docx']);
    expect(writingExtensions(null)).toEqual(['.txt', '.md', '.markdown']);
  });
});

describe('writingOpens', () => {
  it.each([
    ['notes.md', true],
    ['README.MARKDOWN', true],
    ['minutes.TXT', true],
    ['plan.docx', false],
    ['report.pdf', false],
    ['Minutes', false],
    ['notes.md.zip', false],
  ])('reads %s by its name (Word off)', (name, opens) => {
    expect(writingOpens(name, TEXT_ONLY)).toBe(opens);
  });

  it('opens a Word file where the instance offers Word', () => {
    expect(writingOpens('Plan.DOCX', WITH_WORD)).toBe(true);
    expect(writingOpens('report.pdf', WITH_WORD)).toBe(false);
  });

  it('opens nothing where Rédaction is not offered, or switched off', () => {
    expect(writingOpens('notes.md', null)).toBe(false);
    expect(writingOpens('notes.md', { features: { writing_enabled: false } })).toBe(false);
    expect(
      writingOpens('notes.md', {
        ...TEXT_ONLY,
        capabilities: { writing: { enabled: false, family: 'work' } },
      })
    ).toBe(false);
  });
});
