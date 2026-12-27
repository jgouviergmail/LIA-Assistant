/**
 * The long home page's anchors live on (bookmarks, links elsewhere, old footers): a visitor
 * arriving on `/#features` or `/#comparison` is taken to the same section of the full
 * presentation, `/#changelog` to the news page. An anchor the short home page still has is
 * left alone.
 */

import { render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { MovedAnchors } from '../MovedAnchors';

function arrive(hash: string) {
  window.history.replaceState(null, '', `/${hash}`);
}

afterEach(() => {
  window.history.replaceState(null, '', '/');
  document.body.innerHTML = '';
});

describe('MovedAnchors', () => {
  it.each([
    ['#features', '/presentation#features'],
    ['#comparison', '/presentation#comparison'],
    ['#chapter-know', '/presentation#chapter-know'],
    ['#positioning', '/presentation#positioning'],
  ])('takes %s to the same section of the presentation', (hash, target) => {
    const navigate = vi.fn();
    arrive(hash);

    render(
      <MovedAnchors
        presentationHref="/presentation"
        changelogHref="/changelog"
        navigate={navigate}
      />
    );

    expect(navigate).toHaveBeenCalledWith(target);
  });

  it('takes #changelog to the news page', () => {
    const navigate = vi.fn();
    arrive('#changelog');

    render(
      <MovedAnchors
        presentationHref="/presentation"
        changelogHref="/changelog"
        navigate={navigate}
      />
    );

    expect(navigate).toHaveBeenCalledWith('/changelog');
  });

  it('leaves an anchor the home page still has, and an unknown one', () => {
    const navigate = vi.fn();
    const section = document.createElement('section');
    section.id = 'everyday';
    document.body.appendChild(section);

    arrive('#everyday');
    const { unmount } = render(
      <MovedAnchors
        presentationHref="/presentation"
        changelogHref="/changelog"
        navigate={navigate}
      />
    );
    unmount();
    arrive('#nothing-here');
    render(
      <MovedAnchors
        presentationHref="/presentation"
        changelogHref="/changelog"
        navigate={navigate}
      />
    );

    expect(navigate).not.toHaveBeenCalled();
  });
});
