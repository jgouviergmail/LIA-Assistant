/**
 * RelationAvatar — the contact's photo when its card was given one (owner request 2026-12-05),
 * the initials otherwise.
 *
 * What must hold:
 * - a photo is drawn whole in the square, decorative (the name is written beside it);
 * - no photo leaves up to two initials on a tint, never an empty square;
 * - a picture the browser cannot draw brings the initials back.
 *
 * Reading the face (once on screen, once for the page) is the card's: `RelationFace.test.tsx`.
 */

import { describe, expect, it } from 'vitest';

import { fireEvent, renderWithProviders, screen } from '@/__tests__/test-utils';

import { RelationAvatar } from '../RelationAvatar';

const PHOTO = 'data:image/png;base64,iVBORw0KGgo=';

describe('RelationAvatar', () => {
  it('draws the photo whole, decorative beside the name', () => {
    const { container } = renderWithProviders(<RelationAvatar name="Ada Lovelace" photo={PHOTO} />);
    const image = container.querySelector('[data-relation-photo="shown"] img');
    expect(image).toHaveAttribute('src', PHOTO);
    expect(image).toHaveAttribute('alt', '');
    expect(container.firstElementChild).toHaveAttribute('aria-hidden', 'true');
    expect(screen.queryByText('AL')).not.toBeInTheDocument();
  });

  it('keeps up to two initials without a photo', () => {
    const { container } = renderWithProviders(
      <RelationAvatar name="Grace Brewster Hopper" photo={null} />
    );
    expect(screen.getByText('GB')).toBeInTheDocument();
    expect(container.querySelector('img')).not.toBeInTheDocument();
  });

  it('brings the initials back when the browser cannot draw the picture', () => {
    const { container } = renderWithProviders(<RelationAvatar name="John Backus" photo={PHOTO} />);
    const image = container.querySelector('img');
    if (!image) throw new Error('The face must be drawn before it can fail');

    fireEvent.error(image);

    expect(screen.getByText('JB')).toBeInTheDocument();
    expect(container.querySelector('img')).not.toBeInTheDocument();
    expect(container.querySelector('[data-relation-photo]')).not.toBeInTheDocument();
  });
});
