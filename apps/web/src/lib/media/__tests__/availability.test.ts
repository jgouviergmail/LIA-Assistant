/**
 * Whether the Media section and its AI are offered: the operator's switch decides where the
 * configuration carries the capability map, the deployment ceiling otherwise, and the AI never
 * without the section itself.
 */
import { describe, expect, it } from 'vitest';
import { mediaAiAvailable, mediaAvailable } from '../availability';

type Config = Parameters<typeof mediaAiAvailable>[0];

function config(
  features: { media_enabled?: boolean; media_ai_enabled?: boolean },
  switches?: { media?: boolean; media_ai?: boolean }
): Config {
  return {
    features,
    capabilities: switches
      ? Object.fromEntries(
          Object.entries(switches).map(([key, enabled]) => [key, { enabled, family: 'media' }])
        )
      : undefined,
  };
}

describe('the Media AI is offered', () => {
  it('only where the section is', () => {
    expect(
      mediaAiAvailable(
        config({ media_enabled: false, media_ai_enabled: true }, { media: false, media_ai: true })
      )
    ).toBe(false);
  });

  it('never when the operator switched it off, whatever the deployment ships', () => {
    expect(
      mediaAiAvailable(
        config({ media_enabled: true, media_ai_enabled: true }, { media: true, media_ai: false })
      )
    ).toBe(false);
  });

  it('follows the deployment ceiling where no capability map is published', () => {
    expect(mediaAiAvailable(config({ media_enabled: true, media_ai_enabled: true }))).toBe(true);
    expect(mediaAiAvailable(config({ media_enabled: true, media_ai_enabled: false }))).toBe(false);
    expect(mediaAiAvailable(config({ media_enabled: true }))).toBe(false);
  });

  it('when both the section and its AI are on', () => {
    const both = config(
      { media_enabled: true, media_ai_enabled: true },
      { media: true, media_ai: true }
    );
    expect(mediaAvailable(both)).toBe(true);
    expect(mediaAiAvailable(both)).toBe(true);
  });

  it('never before the configuration answers', () => {
    expect(mediaAiAvailable(null)).toBe(false);
    expect(mediaAiAvailable(undefined)).toBe(false);
  });
});
