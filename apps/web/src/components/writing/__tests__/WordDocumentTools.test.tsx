import type { ComponentProps } from 'react';
import { expect, it, vi } from 'vitest';
import { renderWithProviders, screen, userEvent, within } from '@/__tests__/test-utils';

vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const translation = (await import('../../../../locales/en/translation.json')).default;
  const i18n = createInstance();
  await i18n.init({ lng: 'en', resources: { en: { translation } } });
  return { useTranslation: () => ({ t: i18n.t.bind(i18n) }) };
});
import { WordDocumentTools } from '../WordInsertBar';

type Props = ComponentProps<typeof WordDocumentTools>;
type Insertion = Props['insertion'];

function insertion(overrides: Partial<Insertion> = {}): Insertion {
  return {
    image: vi.fn(),
    table: vi.fn(),
    retry: vi.fn(),
    disabled: false,
    busy: false,
    failed: false,
    retryable: false,
    message: 'Inserts at the cursor and keeps the surrounding text.',
    cellLimit: 400,
    ...overrides,
  };
}

function tools(overrides: Partial<Props> = {}): Props {
  return { lng: 'en', hasCursor: true, insertion: insertion(), ...overrides };
}

it('offers the picture and the table as two named icons in one group', () => {
  renderWithProviders(<WordDocumentTools {...tools()} />);

  const group = screen.getByRole('group', { name: 'Insert' });
  expect(
    within(group)
      .getAllByRole('button')
      .map(button => button.textContent)
  ).toEqual(['', '']);
  expect(within(group).getByRole('button', { name: 'Insert image' })).toHaveAttribute(
    'title',
    'Insert image'
  );
  expect(within(group).getByRole('button', { name: 'Insert table' })).toHaveAttribute(
    'aria-expanded',
    'false'
  );
  // The explanation the row no longer prints stays attached to its commands.
  expect(group).toHaveAccessibleDescription(
    'Inserts at the cursor and keeps the surrounding text.'
  );
});

it('asks the size of a table in a line under the row, then inserts and folds it', async () => {
  const user = userEvent.setup();
  const table = vi.fn();
  renderWithProviders(<WordDocumentTools {...tools({ insertion: insertion({ table }) })} />);
  const toggle = screen.getByRole('button', { name: 'Insert table' });
  expect(screen.queryByRole('spinbutton', { name: 'Rows' })).not.toBeInTheDocument();

  await user.click(toggle);
  expect(toggle).toHaveAttribute('aria-expanded', 'true');
  const size = screen.getByRole('group', { name: 'Insert table' });
  expect(size).toHaveTextContent('Table: up to 400 cells.');
  const rows = within(size).getByRole('spinbutton', { name: 'Rows' });
  await user.clear(rows);
  await user.type(rows, '3');
  await user.click(within(size).getByRole('button', { name: 'Insert' }));

  expect(table).toHaveBeenCalledWith(3, 2);
  expect(toggle).toHaveAttribute('aria-expanded', 'false');
  expect(screen.queryByRole('spinbutton', { name: 'Rows' })).not.toBeInTheDocument();
  // The size typed is still there when the line opens again.
  await user.click(toggle);
  expect(screen.getByRole('spinbutton', { name: 'Rows' })).toHaveValue(3);
});

it('refuses a table larger than the document may carry, without a request', async () => {
  const user = userEvent.setup();
  const table = vi.fn();
  renderWithProviders(
    <WordDocumentTools {...tools({ insertion: insertion({ table, cellLimit: 4 }) })} />
  );
  await user.click(screen.getByRole('button', { name: 'Insert table' }));
  const columns = screen.getByRole('spinbutton', { name: 'Columns' });
  await user.clear(columns);
  await user.type(columns, '3');

  const insert = screen.getByRole('button', { name: 'Insert' });
  expect(insert).toHaveAttribute('aria-disabled', 'true');
  await user.click(insert);
  expect(table).not.toHaveBeenCalled();
});

it('keeps its commands reachable and says why they wait when the cursor is nowhere', async () => {
  const user = userEvent.setup();
  const image = vi.fn();
  renderWithProviders(
    <WordDocumentTools
      {...tools({ hasCursor: false, insertion: insertion({ image, disabled: true }) })}
    />
  );
  const picture = screen.getByRole('button', { name: 'Insert image' });

  // Never `disabled`: the command keeps its place in the tab order and says what it waits for.
  expect(picture).toBeEnabled();
  expect(picture).toHaveAttribute('aria-disabled', 'true');
  expect(picture).toHaveAttribute('title', 'Place the cursor in an editable part of the document.');
  expect(screen.getByRole('group', { name: 'Insert' })).toHaveAccessibleDescription(
    'Place the cursor in an editable part of the document.'
  );
  await user.click(screen.getByRole('button', { name: 'Insert table' }));
  expect(screen.queryByRole('spinbutton', { name: 'Rows' })).not.toBeInTheDocument();
});

it('hands the chosen picture to the editor', async () => {
  const user = userEvent.setup();
  const image = vi.fn();
  renderWithProviders(<WordDocumentTools {...tools({ insertion: insertion({ image }) })} />);
  const file = new File(['png'], 'figure.png', { type: 'image/png' });

  await user.upload(screen.getByLabelText('Insert image', { selector: 'input' }), file);

  expect(image).toHaveBeenCalledWith(file);
});

it('shows which way the pages stand and turns them all', async () => {
  const user = userEvent.setup();
  const onChange = vi.fn();
  renderWithProviders(
    <WordDocumentTools {...tools({ page: { value: 'portrait', disabled: false, onChange } })} />
  );
  const page = screen.getByRole('group', { name: 'Page layout' });
  const portrait = within(page).getByRole('button', { name: 'Portrait' });
  const landscape = within(page).getByRole('button', { name: 'Landscape' });

  expect(portrait).toHaveAttribute('aria-pressed', 'true');
  expect(landscape).toHaveAttribute('aria-pressed', 'false');
  expect(page).toHaveAccessibleDescription(
    'Apply orientation to every section while preserving its dimensions and margins.'
  );
  await user.click(landscape);
  expect(onChange).toHaveBeenCalledWith('landscape');
});

it('claims no orientation when the pages differ, and turns none while the document is read', async () => {
  const user = userEvent.setup();
  const onChange = vi.fn();
  renderWithProviders(
    <WordDocumentTools {...tools({ page: { value: null, disabled: true, onChange } })} />
  );

  for (const name of ['Portrait', 'Landscape']) {
    const button = screen.getByRole('button', { name });
    expect(button).toHaveAttribute('aria-pressed', 'false');
    expect(button).toHaveAttribute('aria-disabled', 'true');
    await user.click(button);
  }
  expect(onChange).not.toHaveBeenCalled();
});

it('offers no page command to an editor that sets none', () => {
  renderWithProviders(<WordDocumentTools {...tools()} />);

  expect(screen.queryByRole('group', { name: 'Page layout' })).not.toBeInTheDocument();
});

it('tells a failed insertion and offers the same command again when that can succeed', async () => {
  const user = userEvent.setup();
  const retry = vi.fn();
  renderWithProviders(
    <WordDocumentTools
      {...tools({ insertion: insertion({ failed: true, retryable: true, retry }) })}
    />
  );

  expect(screen.getByRole('alert')).toHaveTextContent('The insertion could not be confirmed.');
  await user.click(screen.getByRole('button', { name: 'Try again' }));
  expect(retry).toHaveBeenCalledTimes(1);
});
