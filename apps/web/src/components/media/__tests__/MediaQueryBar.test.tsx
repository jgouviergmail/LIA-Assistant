/** Shared controls keep native keyboard behavior and translated accessible names. */
import { useState } from 'react';
import { createInstance } from 'i18next';
import { it, expect, vi } from 'vitest';
import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { MediaQueryBar, MediaTitleField } from '../MediaQueryBar';
import { AskToggle } from '../ai/AskToggle';
import { FiltersButton } from '../MediaFilters';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

function Controls({ onSearch }: { onSearch: (text: string) => void }) {
  const [text, setText] = useState('');
  return (
    <MediaQueryBar
      search={
        <MediaTitleField
          value={text}
          onChange={setText}
          onSearch={() => onSearch(text)}
          scope="test-search"
          label={language.t('media.cinema.search_label')}
          placeholder={language.t('media.cinema.search_placeholder')}
        />
      }
      actions={
        <>
          <AskToggle open={false} controls="ai" onToggle={() => undefined} />
          <FiltersButton open={false} controls="filters" count={0} onToggle={() => undefined} />
        </>
      }
    />
  );
}

it.each([
  {
    lng: 'en',
    input: 'Search for a film',
    search: 'Search',
    ai: 'Ask in your own words',
    clear: 'Clear the search',
    filters: 'Filters',
  },
  {
    lng: 'fr',
    input: 'Rechercher un film',
    search: 'Rechercher',
    ai: 'Demande avec tes mots',
    clear: 'Effacer la recherche',
    filters: 'Filtres',
  },
])('submits only an explicit nonempty gesture and keeps clear focus in $lng', async labels => {
  await language.changeLanguage(labels.lng);
  const searched = vi.fn();
  const { user } = renderWithProviders(<Controls onSearch={searched} />);
  const input = screen.getByRole('searchbox', { name: labels.input });
  const submit = screen.getByRole('button', { name: labels.search });
  expect(submit).toHaveAttribute('aria-disabled', 'true');
  await user.click(submit);
  expect(searched).not.toHaveBeenCalled();
  await user.type(input, 'Moon');
  expect(searched).not.toHaveBeenCalled();
  await user.keyboard('{Enter}');
  expect(searched).toHaveBeenLastCalledWith('Moon');
  await user.click(screen.getByRole('button', { name: labels.clear }));
  expect(input).toHaveFocus();
  expect(input).toHaveValue('');
  expect(searched).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('button', { name: labels.ai })).toBeVisible();
  expect(screen.getByRole('button', { name: labels.filters })).toBeVisible();
});
