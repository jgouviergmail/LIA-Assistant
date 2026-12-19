/**
 * The MCP list as the page shows it: the search words, the « active / inactive » chips
 * and the order, applied to the servers the API listed — nothing is fetched again.
 */
import { describe, expect, it } from 'vitest';

import { userMCPServerFixture as server } from '@/__tests__/fixtures/mcp-servers';
import { visibleMCPServers } from '../mcp-server-list';

const NOTES = server({ id: 'a', name: 'Notes', is_enabled: true, created_at: '2026-12-01' });
const CAFE = server({ id: 'b', name: 'Café menu', is_enabled: false, created_at: '2026-12-08' });
const BANK = server({ id: 'c', name: 'Bank', is_enabled: true, created_at: '2026-12-05' });
const ALL = [NOTES, CAFE, BANK];

describe('visibleMCPServers', () => {
  it('keeps every server, by name, when nothing narrows the list', () => {
    expect(visibleMCPServers(ALL, { q: '', state: 'all', sort: 'name' }).map(s => s.id)).toEqual([
      'c',
      'b',
      'a',
    ]);
  });

  it('matches the search words without case or accents', () => {
    expect(visibleMCPServers(ALL, { q: 'CAFE', state: 'all', sort: 'name' })).toEqual([CAFE]);
  });

  it('keeps the servers switched on, or the ones switched off', () => {
    const on = visibleMCPServers(ALL, { q: '', state: 'active', sort: 'name' });
    const off = visibleMCPServers(ALL, { q: '', state: 'inactive', sort: 'name' });

    expect(on.map(s => s.id)).toEqual(['c', 'a']);
    expect(off).toEqual([CAFE]);
  });

  it('orders the newest first on request', () => {
    expect(visibleMCPServers(ALL, { q: '', state: 'all', sort: 'recent' }).map(s => s.id)).toEqual([
      'b',
      'c',
      'a',
    ]);
  });

  it('orders the last used first, a server never used last, by name among them', () => {
    // « Last used » (owner request 2026-12-18): when LIA last called one of its tools.
    const servers = [
      { ...NOTES, last_used_at: '2026-12-10T08:00:00Z' },
      { ...CAFE, last_used_at: null },
      { ...BANK, last_used_at: '2026-12-17T21:30:00Z' },
      server({ id: 'd', name: 'Agenda', last_used_at: undefined }),
    ];
    expect(
      visibleMCPServers(servers, { q: '', state: 'all', sort: 'last_used' }).map(s => s.id)
    ).toEqual(['c', 'a', 'd', 'b']);
  });

  it('orders the most tools first, by name among equals', () => {
    const servers = [
      { ...NOTES, tool_count: 3 },
      { ...CAFE, tool_count: 12 },
      { ...BANK, tool_count: 3 },
    ];
    expect(
      visibleMCPServers(servers, { q: '', state: 'all', sort: 'tools' }).map(s => s.id)
    ).toEqual(['b', 'c', 'a']);
  });
});
