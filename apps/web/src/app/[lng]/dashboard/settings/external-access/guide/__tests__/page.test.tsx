/**
 * The integration guide's route reads the guide of the page's language from the repository and
 * hands it to the screen, untouched: the address is written in by the client, from the server's
 * own view (`ExternalAccessGuide`), never here.
 */
import fs from 'fs';
import path from 'path';
import { isValidElement } from 'react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('@/components/settings/ExternalAccessGuide', () => ({
  ExternalAccessGuide: () => null,
}));

import ExternalAccessGuidePage from '../page';

const GUIDES = path.join(process.cwd(), 'src', 'data', 'guides');

describe('the integration guide route', () => {
  it.each(['en', 'fr', 'de', 'es', 'it', 'zh'])('hands the %s guide to the screen', async lng => {
    const element = await ExternalAccessGuidePage({ params: Promise.resolve({ lng }) });

    expect(isValidElement(element)).toBe(true);
    const props = element.props as { lng: string; content: string };
    expect(props.lng).toBe(lng);
    expect(props.content).toBe(
      fs.readFileSync(path.join(GUIDES, `external-access.${lng}.md`), 'utf-8')
    );
    expect(props.content).toContain('{{REST_URL}}');
  });

  it('reads an unknown language as the default one', async () => {
    const element = await ExternalAccessGuidePage({ params: Promise.resolve({ lng: 'xx' }) });
    const props = element.props as { lng: string; content: string };

    expect(props.content).toBe(
      fs.readFileSync(path.join(GUIDES, `external-access.${props.lng}.md`), 'utf-8')
    );
  });
});
