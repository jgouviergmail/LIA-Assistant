import { beforeEach, describe, expect, it, vi } from 'vitest';
import { newsCommand } from '../commands';
import { NEWS_COMMANDS_STORAGE_KEY } from '@/lib/constants';

describe('owned News command continuity', () => {
  beforeEach(() => sessionStorage.clear());
  it('survives remounts while separating accounts, locales, references and parts', () => {
    const first = newsCommand('owner-a', 'fr:article-1:revision-1:body');
    expect(newsCommand('owner-a', 'fr:article-1:revision-1:body')).toBe(first);
    expect(newsCommand('owner-b', 'fr:article-1:revision-1:body')).not.toBe(first);
    expect(newsCommand('owner-a', 'en:article-1:revision-1:body')).not.toBe(first);
    expect(newsCommand('owner-a', 'fr:article-1:revision-1:metadata')).not.toBe(first);
  });
  it('replaces an identity only for an explicit new act', () => {
    const first = newsCommand('owner', 'ref');
    const retry = newsCommand('owner', 'ref', true);
    expect(retry).not.toBe(first);
    expect(newsCommand('owner', 'ref')).toBe(retry);
  });
  it('refuses corrupt or unavailable continuity before issuing an act', () => {
    sessionStorage.setItem(NEWS_COMMANDS_STORAGE_KEY, '{bad');
    expect(() => newsCommand('owner', 'ref')).toThrow();
    sessionStorage.clear();
    const write = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    expect(() => newsCommand('owner', 'ref')).toThrow();
    write.mockRestore();
  });
});
