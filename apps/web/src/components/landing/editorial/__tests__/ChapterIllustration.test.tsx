/**
 * A chapter's infographic (owner request 2026-12-05): drawn in the page's language, its candidates
 * the pre-generated files with their master's revision, its size claimed before any arrives, its
 * name given by the caller, and read lazily.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import illustrations from '../../../../../public/landing/chapters/manifest.json';
import {
  CHAPTER_ILLUSTRATION_SIZE,
  CHAPTER_ILLUSTRATION_SIZES,
} from '@/lib/landing/chapter-illustrations';

import { ChapterIllustration } from '../ChapterIllustration';

describe('ChapterIllustration', () => {
  it.each(['fr', 'en', 'zh'] as const)('draws the %s picture of a chapter', language => {
    render(
      <ChapterIllustration
        id="act"
        lng={language}
        alt="Infographic: Before, during and after"
        sizes={CHAPTER_ILLUSTRATION_SIZES}
      />
    );
    const image = screen.getByRole('img', { name: 'Infographic: Before, during and after' });
    const revision = illustrations.sources[language].act.sha256.slice(0, 12);

    expect(image).toHaveAttribute(
      'src',
      `/landing/chapters/${language}/act-1024.webp?v=${revision}`
    );
    expect(image.getAttribute('srcset')).toContain(
      `/landing/chapters/${language}/act-640.webp?v=${revision} 640w`
    );
    expect(image.getAttribute('srcset')).toContain(`act-1600.webp?v=${revision} 1600w`);
    expect(image).toHaveAttribute('sizes', CHAPTER_ILLUSTRATION_SIZES);
    // The masters' size, claimed before any candidate arrives: nothing moves under the reader.
    expect(image).toHaveAttribute('width', String(CHAPTER_ILLUSTRATION_SIZE.width));
    expect(image).toHaveAttribute('height', String(CHAPTER_ILLUSTRATION_SIZE.height));
    expect(image).toHaveAttribute('loading', 'lazy');
  });

  it('draws « Beyond agents » too, and a language the site does not draw in English', () => {
    render(
      <ChapterIllustration
        id="arguments"
        lng="pt"
        alt="Infographic: Beyond agents"
        sizes={CHAPTER_ILLUSTRATION_SIZES}
      />
    );
    expect(screen.getByRole('img', { name: 'Infographic: Beyond agents' })).toHaveAttribute(
      'src',
      expect.stringMatching(/^\/landing\/chapters\/en\/arguments-1024\.webp\?v=[0-9a-f]{12}$/)
    );
  });
});
