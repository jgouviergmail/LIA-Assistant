import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, renderWithProviders, screen } from '@/__tests__/test-utils';
import en from '@/../locales/en/translation.json';
import fr from '@/../locales/fr/translation.json';

const language = vi.hoisted(() => ({ value: 'en' }));
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    i18n: { language: language.value },
    t: (key: string, values: Record<string, string> = {}) => {
      const catalog = language.value === 'fr' ? fr : en;
      const template =
        key === 'common.textLimit.count'
          ? catalog.common.textLimit.count
          : key === 'common.textLimit.cut'
            ? catalog.common.textLimit.cut
            : key;
      return template.replace(/\{\{(\w+)\}\}/g, (_, name: string) => values[name] ?? '');
    },
  }),
}));

import { LimitedTextarea } from '../textarea';

afterEach(() => {
  language.value = 'en';
});

function paste(field: HTMLElement, text: string) {
  fireEvent.paste(field, { clipboardData: { getData: () => text } });
}

describe('LimitedTextarea', () => {
  it('says nothing far from its bound, and keeps the caller hint described', () => {
    renderWithProviders(
      <LimitedTextarea
        aria-label="Scene"
        aria-describedby="hint"
        value="short"
        maxLength={100}
        onChange={() => undefined}
      />
    );
    const field = screen.getByRole('textbox', { name: 'Scene' });
    const [hint, limit] = (field.getAttribute('aria-describedby') ?? '').split(' ');
    expect(hint).toBe('hint');
    expect(document.getElementById(limit)).toHaveTextContent('');
    expect(field).toHaveAttribute('maxlength', '100');
  });

  it.each([
    ['en', '1,900 / 2,000 characters'],
    ['fr', '1 900 / 2 000 caractères'],
  ])('says how much of its bound it holds near the bound (%s)', (lng, words) => {
    language.value = lng;
    renderWithProviders(
      <LimitedTextarea
        aria-label="Scene"
        value={'x'.repeat(1900)}
        maxLength={2000}
        onChange={() => undefined}
      />
    );
    expect(screen.getByText(words)).toHaveAttribute('aria-live', 'polite');
  });

  it.each([
    ['en', 'The pasted text was longer than 10 characters: only its beginning was kept.'],
    ['fr', 'Le texte collé dépassait 10 caractères : seul son début a été gardé.'],
  ])('says a paste past its bound was cut (%s)', (lng, words) => {
    language.value = lng;
    renderWithProviders(
      <LimitedTextarea aria-label="Scene" value="" maxLength={10} onChange={() => undefined} />
    );
    paste(screen.getByRole('textbox', { name: 'Scene' }), 'a text far longer than ten');
    expect(screen.getByText(words)).toBeInTheDocument();
  });

  it('says nothing of a paste that fits, and forwards the paste to its caller', () => {
    const onPaste = vi.fn();
    renderWithProviders(
      <LimitedTextarea
        aria-label="Scene"
        value=""
        maxLength={100}
        onChange={() => undefined}
        onPaste={onPaste}
      />
    );
    paste(screen.getByRole('textbox', { name: 'Scene' }), 'fits');
    expect(onPaste).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/pasted text/)).not.toBeInTheDocument();
  });
});
