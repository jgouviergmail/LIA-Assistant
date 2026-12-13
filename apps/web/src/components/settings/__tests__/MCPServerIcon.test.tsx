/**
 * MCPServerIcon — what a server's card shows beside its name: the product icon found for
 * it, else a known server's shipped icon, else the generic glyph. Decorative: the name
 * beside it carries the name, so the image says nothing to assistive technologies.
 */

import { describe, expect, it } from 'vitest';

import { userMCPServerFixture as server } from '@/__tests__/fixtures/mcp-servers';
import { render } from '@/__tests__/test-utils';

import { MCPServerIcon } from '../MCPServerIcon';

const ICON = 'data:image/webp;base64,UklGRg==';

describe('MCPServerIcon', () => {
  it('draws the icon found for the server, silent to assistive technologies', () => {
    const { container } = render(<MCPServerIcon server={server({ icon: ICON })} />);

    const image = container.querySelector('img');
    expect(image?.getAttribute('src')).toBe(ICON);
    expect(image?.getAttribute('alt')).toBe('');
    expect(container.firstElementChild?.getAttribute('aria-hidden')).toBe('true');
  });

  it("draws a known server's shipped icon", () => {
    const { container } = render(<MCPServerIcon server={server({ known_icon: 'github.svg' })} />);

    expect(container.querySelector('img')?.getAttribute('src')).toBe('/mcp-icons/github.svg');
  });

  it('prefers the icon found for the server', () => {
    const { container } = render(
      <MCPServerIcon server={server({ icon: ICON, known_icon: 'github.svg' })} />
    );

    expect(container.querySelector('img')?.getAttribute('src')).toBe(ICON);
  });

  it('draws the generic glyph when there is none', () => {
    const { container } = render(<MCPServerIcon server={server()} />);

    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('svg')).not.toBeNull();
  });
});
