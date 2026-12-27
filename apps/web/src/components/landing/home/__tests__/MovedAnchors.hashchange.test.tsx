/**
 * A moved anchor is followed even when it arrives without a reload: a visitor already on the
 * home page who opens an old link to `/#features` (same document, the browser only changes the
 * hash) is taken to the presentation too.
 */

import { act, render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { MovedAnchors } from '../MovedAnchors';

afterEach(() => {
  window.history.replaceState(null, '', '/');
});

describe('MovedAnchors on a hash change', () => {
  it('follows a moved anchor that arrives after the page is open', () => {
    const navigate = vi.fn();
    window.history.replaceState(null, '', '/');
    render(
      <MovedAnchors
        presentationHref="/presentation"
        changelogHref="/changelog"
        navigate={navigate}
      />
    );
    expect(navigate).not.toHaveBeenCalled();

    act(() => {
      window.history.replaceState(null, '', '/#comparison');
      window.dispatchEvent(new HashChangeEvent('hashchange'));
    });

    expect(navigate).toHaveBeenCalledWith('/presentation#comparison');
  });
});
