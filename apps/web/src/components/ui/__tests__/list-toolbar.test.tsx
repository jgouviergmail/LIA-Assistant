import { useState } from 'react';
import { expect, it } from 'vitest';
import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { Tags } from '@/lib/icons';
import { Input } from '../input';
import { ListChoice, ListField, ListSearch, ListFilters, ListToolbar } from '../list-toolbar';

/** The icon a title leads with: in the theme colour, before the words, never read. */
function expectTitleIcon(label: HTMLElement) {
  const icon = label.firstElementChild;
  expect(icon?.tagName.toLowerCase()).toBe('svg');
  expect(icon).toHaveClass('text-primary');
  expect(icon).toHaveAttribute('aria-hidden', 'true');
}

it('leads a choice’s and a field’s title with its icon, the names staying the words', () => {
  renderWithProviders(
    <>
      <ListChoice
        icon={Tags}
        label="Category"
        value="all"
        options={[{ value: 'all', label: 'All' }]}
        onChange={() => undefined}
      />
      {/* The field a page puts there: the design system's own, as SMS erasure does. */}
      <ListField icon={Tags} label="From" htmlFor="from">
        <Input id="from" type="date" />
      </ListField>
    </>
  );
  expectTitleIcon(screen.getByText('Category'));
  expectTitleIcon(screen.getByText('From'));
  expect(screen.getByRole('combobox', { name: 'Category' })).toBeVisible();
  expect(screen.getByLabelText('From')).toHaveAttribute('type', 'date');
});

it('titles the order it always offers with the sort icon', () => {
  renderWithProviders(
    <ListToolbar
      query=""
      onQuery={() => undefined}
      searchLabel="Search records"
      sort="recent"
      onSort={() => undefined}
      sortLabel="Sort by"
      sortOptions={[{ value: 'recent', label: 'Newest' }]}
      active={[]}
    />
  );
  expectTitleIcon(screen.getByText('Sort by'));
  expect(screen.getByRole('combobox', { name: 'Sort by' })).toBeVisible();
});

function ControlledSearch() {
  const [query, setQuery] = useState('');
  return (
    <>
      <ListSearch query={query} onQuery={setQuery} searchLabel="Search records" />
      <output aria-label="Applied query">{query}</output>
    </>
  );
}

it('keeps every typed character while the controlled list applies each change', async () => {
  const { user } = renderWithProviders(<ControlledSearch />);
  const search = screen.getByRole('searchbox', { name: 'Search records' });
  await user.type(search, 'été vacances');
  expect(search).toHaveValue('été vacances');
  expect(screen.getByLabelText('Applied query')).toHaveTextContent('été vacances');
  await user.keyboard('{Escape}');
  expect(search).toHaveValue('');
  expect(screen.getByLabelText('Applied query')).toBeEmptyDOMElement();
});

it('keeps a dense desktop filter form out of the reading path until explicitly opened', async () => {
  const { user } = renderWithProviders(
    <ListFilters active={['Unread']} collapse="always">
      <button>Apply interval</button>
    </ListFilters>
  );
  expect(screen.queryByRole('button', { name: 'Apply interval' })).not.toBeInTheDocument();
  await user.click(screen.getByText('common.filters'));
  expect(screen.getByRole('button', { name: 'Apply interval' })).toBeVisible();
});
