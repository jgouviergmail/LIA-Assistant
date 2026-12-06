/** A public page's address: linked only when a browser may open it (News and Media alike). */
import { describe, expect, it } from 'vitest';
import { openableUrl } from '@/lib/web-address';

describe('a page’s address', () => {
  it('is opened when it is a plain web address', () => {
    expect(openableUrl('https://site.example/a?b=c')).toBe('https://site.example/a?b=c');
    expect(openableUrl('http://site.example/')).toBe('http://site.example/');
  });
  it.each([
    'javascript:alert(1)',
    'data:text/html,<script>alert(1)</script>',
    'ftp://site.example/file',
    'https://user:secret@site.example/a',
    '/relative/path',
    'not an address',
    '',
  ])('is never a link when a browser should not open it: %s', address => {
    expect(openableUrl(address)).toBeNull();
  });
});
