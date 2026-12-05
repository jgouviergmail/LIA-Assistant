import type { ComponentType } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, userEvent, waitFor, within } from '@/__tests__/test-utils';
import type { RequestConfig } from '@/lib/api-client';
import type { WritingSnapshot } from '@/types/writing';

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const translation = (await import('../../../../locales/en/translation.json')).default;
  const i18n = createInstance();
  await i18n.init({ lng: 'en', resources: { en: { translation } } });
  return { useTranslation: () => ({ t: i18n.t.bind(i18n) }) };
});
vi.mock('@/lib/api-client', async importOriginal => {
  const actual = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...actual, default: { ...actual.default, get } };
});
/** The Word engine's page, reduced to what the history decides about it. */
function WordVersion(props: { number: number; saved: string; before: string | null | undefined }) {
  return (
    <div
      data-testid="word-version"
      data-number={props.number}
      data-saved={props.saved}
      data-before={props.before === undefined ? 'unreadable' : (props.before ?? 'none')}
    />
  );
}
// The stand-in takes the props the history gives its reader: no prop is invented here.
vi.mock('next/dynamic', () => ({ default: (): ComponentType<never> => WordVersion }));
import { WritingHistory } from '../WritingHistory';

function snapshot(
  revision: number,
  text: string,
  overrides: Partial<WritingSnapshot> = {}
): WritingSnapshot {
  return {
    document: {
      id: 'doc',
      title: 'Notes',
      format: 'md',
      revision,
      created_at: '2026-11-23T10:00:00Z',
      updated_at: '2026-11-23T11:00:00Z',
      archived: false,
      has_original: false,
    },
    text,
    ...overrides,
  };
}

let versions: WritingSnapshot[];

/** The versions the page asked for, in order, with the representation it asked them in. */
function reads() {
  return get.mock.calls
    .filter(([url]) => !String(url).endsWith('/history'))
    .map(([, config]) => (config as RequestConfig).params);
}

beforeEach(() => {
  versions = [snapshot(1, 'First'), snapshot(2, 'Second'), snapshot(3, 'Third')];
  get.mockReset().mockImplementation(async (url: string, config?: RequestConfig) => {
    if (url.endsWith('/history'))
      return {
        revisions: versions.toReversed().map(item => ({
          number: item.document.revision,
          kind: 'edit',
          restored_from: null,
          created_at: item.document.updated_at,
        })),
        total: versions.length,
        page_size: 25,
      };
    return versions.find(item => item.document.revision === config?.params?.revision);
  });
});

afterEach(() => {
  vi.restoreAllMocks();
});

const props = { lng: 'en' as const, ready: true, onApply: vi.fn(), onBusy: vi.fn() };

async function open(number: number) {
  const row = await screen.findByRole('button', { name: new RegExp(`Version ${number}`) });
  await userEvent.click(row);
  const item = row.closest('li');
  if (!item) throw new Error('A version must be a list item');
  return item;
}

it('shows what the selected version changed in one text, even after restoring', async () => {
  const view = renderWithProviders(<WritingHistory {...props} head={versions[2]} />);
  const row = await open(2);

  const changes = await within(row).findByRole('region', { name: 'Changes in this version' });
  expect(changes.querySelector('mark')).toHaveTextContent('Second');
  expect(changes.querySelector('del')).toHaveTextContent('First');
  // One text: the version before is read in it, never beside it.
  expect(within(row).queryByText('Before')).not.toBeInTheDocument();
  expect(within(row).queryByText('After')).not.toBeInTheDocument();
  expect(row.querySelector('time')).toHaveAttribute('datetime', versions[1].document.updated_at);

  view.rerender(<WritingHistory {...props} head={snapshot(4, 'First')} />);
  expect(changes.querySelector('mark')).toHaveTextContent('Second');
  await open(3);
  expect(await screen.findByRole('region', { name: 'Changes in this version' })).toHaveTextContent(
    'Third'
  );
  expect(screen.getAllByRole('region', { name: 'Changes in this version' })).toHaveLength(1);
});

it('asks for the words alone, and never twice for a version it already read', async () => {
  renderWithProviders(<WritingHistory {...props} head={versions[2]} />);

  await open(2);
  await screen.findByRole('region', { name: 'Changes in this version' });
  expect(reads()).toEqual(
    expect.arrayContaining([
      { revision: 2, representation: 'text' },
      { revision: 1, representation: 'text' },
    ])
  );
  expect(reads()).toHaveLength(2);

  // Version 2 was read as its own row: opening version 3 reads version 3 alone.
  await open(3);
  expect(await screen.findByRole('region', { name: 'Changes in this version' })).toHaveTextContent(
    'Third'
  );
  expect(reads()).toHaveLength(3);
  expect(reads()[2]).toEqual({ revision: 3, representation: 'text' });

  // Back on a version already read: nothing is asked again.
  await open(2);
  expect(await screen.findByRole('region', { name: 'Changes in this version' })).toHaveTextContent(
    'Second'
  );
  expect(reads()).toHaveLength(3);
});

it('opens on the first change and walks the changes one by one, round the text', async () => {
  versions = [
    snapshot(1, 'one two three four five six'),
    snapshot(2, 'uno two three quatre five seis'),
  ];
  // jsdom lays nothing out: each change is given a place, the text a height.
  vi.spyOn(HTMLElement.prototype, 'offsetTop', 'get').mockImplementation(function (
    this: HTMLElement
  ) {
    return this.dataset.change === undefined ? 0 : 1000 * (Number(this.dataset.change) + 1);
  });
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(20);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(400);
  renderWithProviders(<WritingHistory {...props} head={versions[1]} />);
  const row = await open(2);
  const changes = await within(row).findByRole('region', { name: 'Changes in this version' });
  // The text turns in a box of its own, which the keyboard can stop on to turn it too.
  const text = within(changes).getByRole('group', { name: 'Content' });
  expect(text).toHaveAttribute('tabindex', '0');
  const current = () => changes.querySelector('[aria-current]');

  expect(within(changes).getByRole('status')).toHaveTextContent('Change 1 of 3');
  expect(current()).toHaveTextContent('oneuno');
  // The first change stands in the middle of the text: 1000 - (400 - 20) / 2.
  expect(text.scrollTop).toBe(810);

  await userEvent.click(within(changes).getByRole('button', { name: 'Next change' }));
  expect(within(changes).getByRole('status')).toHaveTextContent('Change 2 of 3');
  expect(current()).toHaveTextContent('fourquatre');
  expect(text.scrollTop).toBe(1810);

  await userEvent.click(within(changes).getByRole('button', { name: 'Previous change' }));
  await userEvent.click(within(changes).getByRole('button', { name: 'Previous change' }));
  // Before the first one, the last.
  expect(within(changes).getByRole('status')).toHaveTextContent('Change 3 of 3');
  expect(current()).toHaveTextContent('sixseis');
  await userEvent.click(within(changes).getByRole('button', { name: 'Next change' }));
  expect(within(changes).getByRole('status')).toHaveTextContent('Change 1 of 3');
});

it('shows a version with nothing before it as it is, with nothing to walk', async () => {
  renderWithProviders(<WritingHistory {...props} head={versions[2]} />);
  const row = await open(1);

  const changes = await within(row).findByRole('region', { name: 'Changes in this version' });
  expect(changes).toHaveTextContent('First');
  expect(changes.querySelector('mark')).toBeNull();
  expect(within(changes).queryByRole('button', { name: 'Next change' })).not.toBeInTheDocument();
  expect(reads()).toEqual([{ revision: 1, representation: 'text' }]);
});

it('reads a changed title and changed protected passages in that same text', async () => {
  versions = [
    snapshot(1, 'Same words', { protected_phrases: ['kept', 'dropped'] }),
    {
      ...snapshot(2, 'Same words', { protected_phrases: ['kept', 'added'] }),
      document: { ...snapshot(2, '').document, title: 'Renamed' },
    },
  ];
  renderWithProviders(<WritingHistory {...props} head={versions[1]} />);
  const row = await open(2);
  const changes = await within(row).findByRole('region', { name: 'Changes in this version' });

  // The words did not change: nothing to walk, and what else changed is said.
  expect(within(changes).queryByRole('button', { name: 'Next change' })).not.toBeInTheDocument();
  const removed = Array.from(changes.querySelectorAll('del'), item => item.textContent);
  const added = Array.from(changes.querySelectorAll('mark'), item => item.textContent);
  expect(removed).toEqual(['Notes', 'dropped']);
  expect(added).toEqual(['Renamed', 'added']);
  expect(within(changes).getByText('kept').closest('del, mark')).toBeNull();
});

/** A saved Word version, with the package the editor opens. */
function page(revision: number, text: string, file: string | null = `package-${revision}`) {
  const version = snapshot(revision, text, {
    word_blocks: [{ id: 0, text, editable: true, heading: null }],
    ...(file && { native_editor: { revision, file_base64: file, anchors: [] } }),
  });
  return { ...version, document: { ...version.document, format: 'docx' as const } };
}

it('opens a Word version on its own page, with the package of the version before it', async () => {
  versions = [page(1, 'First'), page(2, 'Second'), page(3, 'Third')];
  renderWithProviders(<WritingHistory {...props} head={versions[2]} />);

  await open(3);
  const reader = await screen.findByTestId('word-version');

  // The page needs both packages: they are read as the editor reads the document.
  expect(reads()).toEqual([
    { revision: 3, representation: 'native' },
    { revision: 2, representation: 'native' },
  ]);
  expect(reader).toHaveAttribute('data-number', '3');
  expect(reader).toHaveAttribute('data-saved', 'package-3');
  expect(reader).toHaveAttribute('data-before', 'package-2');
  // The words are not told a second time under the page.
  expect(screen.queryByRole('region', { name: 'Changes in this version' })).not.toBeInTheDocument();
});

it('opens the first Word version on its page alone', async () => {
  versions = [page(1, 'First'), page(2, 'Second')];
  renderWithProviders(<WritingHistory {...props} head={versions[1]} />);

  await open(1);

  expect(await screen.findByTestId('word-version')).toHaveAttribute('data-before', 'none');
  expect(reads()).toEqual([{ revision: 1, representation: 'native' }]);
});

it('shows a Word version as it is when the version before it cannot be read, never in words', async () => {
  versions = [page(1, 'First words', null), page(2, 'Second words')];
  renderWithProviders(<WritingHistory {...props} head={versions[1]} />);

  await open(2);

  expect(await screen.findByTestId('word-version')).toHaveAttribute('data-before', 'unreadable');
  expect(screen.queryByRole('region', { name: 'Changes in this version' })).not.toBeInTheDocument();
});

it('says a Word version cannot be shown formatted when its own package is missing', async () => {
  versions = [page(1, 'First words'), page(2, 'Second words', null)];
  renderWithProviders(<WritingHistory {...props} head={versions[1]} />);

  const row = await open(2);

  expect(await within(row).findByRole('alert')).toHaveTextContent(
    'This version cannot be shown formatted'
  );
  // Its words are never told in place of its page.
  expect(screen.queryByRole('region', { name: 'Changes in this version' })).not.toBeInTheDocument();
  expect(screen.queryByTestId('word-version')).not.toBeInTheDocument();
  // The version is still offered for download.
  expect(within(row).getByRole('link', { name: /^Download/ })).toBeVisible();
});

it('keeps the last versions opened laid out, and shows one again at once', async () => {
  versions = [page(1, 'First'), page(2, 'Second'), page(3, 'Third')];
  renderWithProviders(<WritingHistory {...props} head={versions[2]} />);

  await open(3);
  const third = await screen.findByTestId('word-version');
  await open(2);
  await waitFor(() => expect(screen.getAllByTestId('word-version')).toHaveLength(2));
  const readsBefore = reads().length;

  // Back on version 3: the same page, still laid out, and nothing read again.
  const row = await open(3);
  expect(within(row).getByTestId('word-version')).toBe(third);
  expect(third.closest('[hidden]')).toBeNull();
  expect(reads()).toHaveLength(readsBefore);
  // Version 2 stays laid out, hidden, while version 3 is read.
  const kept = screen
    .getAllByTestId('word-version')
    .find(element => element.getAttribute('data-number') === '2');
  expect(kept?.closest('[hidden]')).not.toBeNull();
});

it('lets the versions kept laid out go with their page: back on it, none opens unseen', async () => {
  versions = [page(1, 'First'), page(2, 'Second'), page(3, 'Third')];
  get.mockImplementation(async (url: string, config?: RequestConfig) => {
    if (url.endsWith('/history')) {
      const offset = Number(config?.params?.offset ?? 0);
      return {
        revisions: versions
          .toReversed()
          .slice(offset, offset + 2)
          .map(item => ({
            number: item.document.revision,
            kind: 'edit',
            restored_from: null,
            created_at: item.document.updated_at,
          })),
        total: versions.length,
        page_size: 2,
      };
    }
    return versions.find(item => item.document.revision === config?.params?.revision);
  });
  renderWithProviders(<WritingHistory {...props} head={versions[2]} />);

  await open(3);
  await screen.findByTestId('word-version');
  // The pagination reads its labels through its own translation: matched by their end.
  await userEvent.click(screen.getByRole('button', { name: /next$/i }));
  await screen.findByRole('button', { name: /Version 1/ });
  expect(screen.queryByTestId('word-version')).not.toBeInTheDocument();

  // Back on the first page: nothing selected, so no Word page is laid out again in the dark.
  await userEvent.click(screen.getByRole('button', { name: /previous$/i }));
  await screen.findByRole('button', { name: /Version 3/ });
  expect(screen.queryByTestId('word-version')).not.toBeInTheDocument();
});
