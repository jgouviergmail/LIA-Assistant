/**
 * The circle (ADR peers) in the public campaign: three people Alex is connected with, what each
 * side shares with the other — a calendar in detail or as availability, task titles — and a
 * request waiting with its message. Fictional; the mirrors hold the exact wire fields the
 * section reads (`PeerConnectionsSettings`), as `e2e/smoke/peer-connections.spec.ts` does.
 */
import type { LandingProofRoute } from './landing-proof-data';

export const PEERS_NAMES = ['peers'] as const;

interface ShareItem {
  domain: string;
  level: string;
}
interface ConnectionRow {
  id: string;
  peer_id: string;
  peer_display_name: string;
  peer_email_hint: string;
  status: string;
  direction: string | null;
  requested_at: string;
  responded_at: string | null;
  context_message: string | null;
  my_shares: ShareItem[];
  their_shares: ShareItem[];
}

function connection(
  index: number,
  name: string,
  hint: string,
  mine: ShareItem[],
  theirs: ShareItem[]
): ConnectionRow {
  return {
    id: `capture-connection-${index}`,
    peer_id: `capture-peer-${index}`,
    peer_display_name: name,
    peer_email_hint: hint,
    status: 'accepted',
    direction: null,
    requested_at: `2026-09-${String(10 + index * 4).padStart(2, '0')}T08:00:00Z`,
    responded_at: `2026-09-${String(10 + index * 4).padStart(2, '0')}T09:30:00Z`,
    context_message: null,
    my_shares: mine,
    their_shares: theirs,
  };
}

const CONNECTIONS: ConnectionRow[] = [
  connection(
    1,
    'Sam Demo',
    's…@e….test',
    [
      { domain: 'calendar', level: 'details' },
      { domain: 'task', level: 'titles' },
    ],
    [{ domain: 'calendar', level: 'availability' }]
  ),
  connection(
    2,
    'Camille Demo',
    'c…@e….test',
    [{ domain: 'calendar', level: 'availability' }],
    [
      { domain: 'calendar', level: 'details' },
      { domain: 'task', level: 'titles' },
    ]
  ),
  connection(
    3,
    'Morgan Demo',
    'm…@e….test',
    [{ domain: 'task', level: 'titles' }],
    [{ domain: 'task', level: 'titles' }]
  ),
];

const REQUESTS: ConnectionRow[] = [
  {
    id: 'capture-request-1',
    peer_id: 'capture-peer-lou',
    peer_display_name: 'Lou Demo',
    peer_email_hint: 'l…@e….test',
    status: 'pending',
    direction: 'incoming',
    requested_at: '2026-10-11T18:20:00Z',
    responded_at: null,
    context_message: 'Shall we share our workshop calendars for Saturday?',
    my_shares: [],
    their_shares: [],
  },
];

export function peersScreenshotRoutes(): LandingProofRoute[] {
  return [
    { url: '**/api/v1/peers/me', json: { discovery_enabled: true } },
    { url: '**/api/v1/peers/requests', json: REQUESTS },
    { url: '**/api/v1/peers/connections', json: CONNECTIONS },
    { url: '**/api/v1/peers/blocks', json: [] },
    { url: '**/api/v1/peers/access-log', json: [] },
  ];
}
