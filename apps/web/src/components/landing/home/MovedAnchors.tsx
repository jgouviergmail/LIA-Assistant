'use client';

/**
 * The long home page's anchors live on: bookmarks, links elsewhere and old footers point at
 * `/#features`, `/#comparison`, `/#chapter-…`. Their sections moved to the full presentation
 * (owner, 2026-12-19), the news band to its own page; a visitor arriving with one of them — on
 * load, or by a hash change on the open page — is taken there, without a history entry. An
 * anchor the short home page has is left alone.
 */

import { useEffect } from 'react';

/** The sections that moved to `/presentation`, by the id they kept. */
const MOVED_TO_PRESENTATION = new Set([
  'positioning',
  'arguments',
  'comparison',
  'integrations',
  'gallery',
  'features',
  'personal-context',
  'basics',
  'transparency',
  'day',
  'platform',
  'technology',
  'blog',
]);

interface MovedAnchorsProps {
  /** The presentation page, localized. */
  presentationHref: string;
  /** The news page, localized. */
  changelogHref: string;
  /** How to leave; replaced in tests (the default adds no history entry). */
  navigate?: (url: string) => void;
}

function replaceLocation(url: string): void {
  window.location.replace(url);
}

export function MovedAnchors({
  presentationHref,
  changelogHref,
  navigate = replaceLocation,
}: MovedAnchorsProps) {
  useEffect(() => {
    const follow = () => {
      const id = decodeURIComponent(window.location.hash.slice(1));
      if (!id || document.getElementById(id)) return;
      if (id === 'changelog') {
        navigate(changelogHref);
      } else if (MOVED_TO_PRESENTATION.has(id) || id.startsWith('chapter-')) {
        navigate(`${presentationHref}#${id}`);
      }
    };
    follow();
    // An old link opened from the home page itself changes the hash without a reload.
    window.addEventListener('hashchange', follow);
    return () => window.removeEventListener('hashchange', follow);
  }, [presentationHref, changelogHref, navigate]);

  return null;
}
