/**
 * `filter-panel` — a list's filters behind one button, what is applied shown as chips.
 *
 * A shared primitive resolves its own words from the active locale: they are read here from
 * the real English and French files, never from an echo of their keys.
 */
import { useId, useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import en from '@/../locales/en/translation.json';
import fr from '@/../locales/fr/translation.json';

const language = vi.hoisted(() => ({ value: 'en' }));
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, options?: { count?: number; name?: string }) => {
      const common: Record<string, unknown> = (language.value === 'fr' ? fr : en).common;
      const name = key.replace('common.', '');
      const plural = options?.count === undefined ? '' : options.count === 1 ? '_one' : '_other';
      const found = common[`${name}${plural}`] ?? common[name];
      const text = typeof found === 'string' ? found : key;
      return text
        .replace('{{count}}', String(options?.count ?? ''))
        .replace('{{name}}', options?.name ?? '');
    },
  }),
}));

import {
  AppliedFilters,
  FILTERS_BUTTON_FOCUS,
  FilterField,
  FilterGroup,
  FiltersButton,
  FiltersPanel,
} from '../filter-panel';

function Bar({ clearLabel }: { clearLabel?: string }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [applied, setApplied] = useState(['Sport', 'Culture']);
  return (
    <>
      <FiltersButton
        open={open}
        controls={id}
        count={applied.length}
        onToggle={() => setOpen(value => !value)}
      />
      <AppliedFilters
        filters={applied.map(label => ({
          key: label,
          label,
          onRemove: () => setApplied(current => current.filter(kept => kept !== label)),
        }))}
        clearLabel={clearLabel}
        onClear={() => setApplied([])}
      />
      <FiltersPanel id={id} open={open}>
        <FilterGroup label="Genres">
          <button type="button">Sport</button>
        </FilterGroup>
        <FilterField label="Country" htmlFor="country">
          <select id="country">
            <option>France</option>
          </select>
        </FilterField>
      </FiltersPanel>
    </>
  );
}

afterEach(() => {
  language.value = 'en';
});

describe('a list’s filter bar', () => {
  it.each([
    ['en', en.common],
    ['fr', fr.common],
  ])('names its button, its count and its applied chips in the reader’s language (%s)', (lng, common) => {
    language.value = lng;
    renderWithProviders(<Bar />);
    const button = screen.getByRole('button', { name: new RegExp(`^${common.filters}`) });
    expect(button).toHaveAttribute('aria-expanded', 'false');
    // Said once, as a sentence: the visible figure is not read a second time.
    expect(button).toHaveAccessibleName(
      `${common.filters} ${common.filters_applied_other.replace('{{count}}', '2')}`
    );
    expect(button.querySelector('span[aria-hidden="true"]')).toHaveTextContent(/^2$/);
    const applied = screen.getByRole('group', { name: common.filters_applied_label });
    expect(
      within(applied).getByRole('button', {
        name: common.filters_remove.replace('{{name}}', 'Sport'),
      })
    ).toHaveAttribute('aria-pressed', 'true');
    expect(within(applied).getByRole('button', { name: common.filters_reset })).toBeVisible();
  });

  it('opens its panel as a named region, with its groups and labelled fields', async () => {
    const { user } = renderWithProviders(<Bar />);
    expect(screen.queryByRole('region', { name: en.common.filters })).toBeNull();
    await user.click(screen.getByRole('button', { name: new RegExp(`^${en.common.filters}`) }));
    const panel = screen.getByRole('region', { name: en.common.filters });
    expect(within(panel).getByRole('group', { name: 'Genres' })).toBeVisible();
    expect(within(panel).getByRole('combobox', { name: 'Country' })).toBeVisible();
  });

  it('takes a filter away by its chip, says one filter in the singular, and clears them all', async () => {
    const { user } = renderWithProviders(<Bar clearLabel="Show everything" />);
    await user.click(
      screen.getByRole('button', { name: en.common.filters_remove.replace('{{name}}', 'Sport') })
    );
    expect(
      screen.getByRole('button', { name: new RegExp(`^${en.common.filters}`) })
    ).toHaveAccessibleName(
      `${en.common.filters} ${en.common.filters_applied_one.replace('{{count}}', '1')}`
    );
    // The caller's own words for « clear », when its list has some.
    await user.click(screen.getByRole('button', { name: 'Show everything' }));
    expect(screen.queryByRole('group', { name: en.common.filters_applied_label })).toBeNull();
    expect(
      screen.getByRole('button', { name: en.common.filters })
    ).toHaveAccessibleName(en.common.filters);
  });

  it('marks its button as where the keyboard goes once the last chip is gone', () => {
    renderWithProviders(<Bar />);
    expect(document.querySelector(FILTERS_BUTTON_FOCUS)).toBe(
      screen.getByRole('button', { name: new RegExp(`^${en.common.filters}`) })
    );
  });
});
