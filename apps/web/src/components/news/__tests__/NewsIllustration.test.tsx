import { fireEvent } from '@testing-library/react';
import { expect, it } from 'vitest';
import { renderWithProviders } from '@/__tests__/test-utils';
import { NewsIllustration } from '../NewsIllustration';
import { item } from './fixtures';

const COVER = '[data-news-cover="placeholder"]';

it('wears the neutral cover without a picture, and never asks for one', () => {
  const { container } = renderWithProviders(
    <NewsIllustration reference={item.ref} available={false} />
  );
  expect(container.querySelector(COVER)).not.toBeNull();
  expect(container.querySelector('img')).toBeNull();
  // Decorative: the title beside it says what the article is.
  expect(container.firstElementChild).toHaveAttribute('aria-hidden', 'true');
});

it('keeps the cover under a picture until it is painted, then shows the picture alone', () => {
  const { container } = renderWithProviders(<NewsIllustration reference={item.ref} available />);
  const picture = container.querySelector('img');
  expect(picture).toHaveAttribute('src', expect.stringContaining(item.ref.revision_id ?? ''));
  expect(picture).toHaveAttribute('alt', '');
  expect(container.querySelector(COVER)).not.toBeNull();
  fireEvent.load(picture!);
  expect(container.querySelector(COVER)).toBeNull();
  expect(container.querySelector('img')).toBe(picture);
});

it('falls back to the cover when a picture fails, and tries another revision’s', () => {
  const { container, rerender } = renderWithProviders(
    <NewsIllustration reference={item.ref} available />
  );
  fireEvent.error(container.querySelector('img')!);
  expect(container.querySelector('img')).toBeNull();
  expect(container.querySelector(COVER)).not.toBeNull();
  rerender(
    <NewsIllustration
      reference={{ article_id: item.id, revision_id: 'changed-revision' }}
      available
    />
  );
  expect(container.querySelector('img')).toHaveAttribute(
    'src',
    expect.stringContaining('changed-revision')
  );
});

it('reads a kept copy’s picture from the copy, and loads the first pictures at once', () => {
  const { container } = renderWithProviders(
    <NewsIllustration
      reference={{ article_id: null, revision_id: null, saved_id: 'kept-copy' }}
      available={null}
      eager
    />
  );
  const picture = container.querySelector('img');
  expect(picture).toHaveAttribute('src', expect.stringContaining('/news/saved/kept-copy/image'));
  expect(picture).toHaveAttribute('loading', 'eager');
});
