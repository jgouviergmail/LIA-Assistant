import type { UserMCPServer } from '@/hooks/useUserMCPServers';
import { Server } from '@/lib/icons';
import { KNOWN_MCP_ICON_PATH } from '@/lib/mcp-known-servers';

import { ComposioLogo } from './ComposioLogo';

/**
 * What a server's card shows beside its name: the product icon found for its address,
 * else a known server's icon shipped with this application, else the servers' glyph.
 *
 * A product mark is drawn for a light ground (a black mark vanishes on a dark card), so
 * it stands on a white chip whatever the theme. The found icon is a WebP the server
 * re-encoded, as a data URI: nothing is fetched from a vendor by the page. Decorative:
 * the name beside it carries the name.
 *
 * A Composio server shows its toolkit's logo at the vendor (ADR-413): its address is
 * the platform's session, never looked up.
 */
export function MCPServerIcon({ server }: { server: UserMCPServer }) {
  if (server.managed_by === 'composio') return <ComposioLogo url={server.platform_logo} />;
  const src =
    server.icon || (server.known_icon ? `${KNOWN_MCP_ICON_PATH}${server.known_icon}` : null);
  if (!src) {
    return (
      <div aria-hidden="true" className="shrink-0 rounded-lg bg-primary/10 p-2">
        <Server className="h-4 w-4 text-primary" />
      </div>
    );
  }
  return (
    <div
      aria-hidden="true"
      className="flex size-8 shrink-0 items-center justify-center rounded-lg border bg-white"
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- a 64 px data URI or a static icon of public/, no optimizer */}
      <img
        src={src}
        alt=""
        width={24}
        height={24}
        decoding="async"
        className="size-6 object-contain"
      />
    </div>
  );
}
