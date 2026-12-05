import { act } from 'react';
import { beforeEach, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, userEvent, waitFor } from '@/__tests__/test-utils';
import {
  EMPTY_VERSION_STATE,
  NativeVersionSession,
  type VersionPage,
  type VersionSessionState,
} from '@/lib/writing/native-version';
import type { VersionOutline } from '@/lib/writing/version-outline';

const { open } = vi.hoisted(() => ({ open: vi.fn() }));
vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const translation = (await import('../../../../locales/en/translation.json')).default;
  const i18n = createInstance();
  await i18n.init({ lng: 'en', resources: { en: { translation } } });
  return { useTranslation: () => ({ t: i18n.t.bind(i18n) }) };
});
// The engine opens nothing here: the session is the real one, on a page that records what the
// version page asks of it.
vi.mock('@/lib/writing/native-version', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/writing/native-version')>()),
  openNativeVersion: open,
}));
import NativeWordVersion from '../NativeWordVersion';

/** A page of the engine, reduced to what the version page asks of it. */
function fakePage() {
  const scrollTo = vi.fn(async (_id: string) => true);
  const scrollIntoView = vi.fn(async (_input: { target: { blockId: string } }) => true);
  const replace = vi.fn();
  const page: VersionPage = {
    ui: {
      trackChanges: { observe: () => () => undefined, list: () => [], scrollTo },
      decorations: { highlight: () => ({ replace, dispose: vi.fn() }) },
      viewport: { scrollIntoView },
    },
    setZoomMode: vi.fn(),
    destroy: vi.fn(),
  };
  return { page, scrollTo, scrollIntoView, replace };
}

interface Opened {
  session: NativeVersionSession;
  page: ReturnType<typeof fakePage>;
  error: () => void;
  packages: { saved: string; before: string | null | undefined };
  author: string;
}

let opened: Opened[];

function opening(initial: Partial<VersionSessionState> = {}) {
  open.mockImplementation(
    async (
      _hosts: { compared: HTMLElement; saved: HTMLElement },
      packages: Opened['packages'],
      author: string,
      _signal: AbortSignal,
      callbacks: { state: (state: VersionSessionState) => void; error: () => void }
    ) => {
      const page = fakePage();
      const state = { ...EMPTY_VERSION_STATE, ...initial };
      const session = new NativeVersionSession(page.page, state, callbacks.state);
      callbacks.state(state);
      opened.push({ session, page, error: callbacks.error, packages, author });
      return session;
    }
  );
}

async function shown() {
  await waitFor(() => expect(opened).toHaveLength(1));
  return opened[0];
}

const outline = (overrides: Partial<VersionOutline> = {}): VersionOutline => ({
  marked: [
    { id: 'A1', added: false },
    { id: 'B2', added: true },
  ],
  removed: 0,
  layout: false,
  styles: false,
  ...overrides,
});

const props = { lng: 'en' as const, number: 3, saved: 'package-3', before: 'package-2' };

beforeEach(() => {
  opened = [];
  open.mockReset();
  opening();
});

it('shows the saved page at once, then walks the paragraphs outlined on it, round the page', async () => {
  renderWithProviders(<NativeWordVersion {...props} />);
  const version = await shown();

  expect(version.packages).toEqual({ saved: 'package-3', before: 'package-2' });
  expect(version.author).toBe('Version 3');
  expect(screen.getByRole('status')).toHaveTextContent('Finding what this version changed…');

  act(() => version.session.showOutline(outline({ removed: 1, layout: true })));

  expect(
    screen.getByText(
      'Changed paragraphs are marked in orange in the margin, added paragraphs in green.'
    )
  ).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('Change 1 of 2');
  expect(screen.getByText('1 removed paragraph no longer appears on the page.')).toBeVisible();
  expect(screen.getByText('The page layout changed: orientation, size or margins.')).toBeVisible();
  // Opened on its first change, brought to the middle of the window.
  await waitFor(() => expect(version.page.scrollIntoView).toHaveBeenCalledTimes(1));
  expect(version.page.scrollIntoView.mock.calls[0][0].target.blockId).toBe('A1');

  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Next change' }));
  expect(screen.getByRole('status')).toHaveTextContent('Change 2 of 2');
  expect(version.page.scrollIntoView.mock.calls.at(-1)?.[0].target.blockId).toBe('B2');
  await user.click(screen.getByRole('button', { name: 'Next change' }));
  expect(screen.getByRole('status')).toHaveTextContent('Change 1 of 2');
  expect(version.page.scrollIntoView.mock.calls.at(-1)?.[0].target.blockId).toBe('A1');
});

it('says while it marks that the paragraphs are outlined meanwhile', async () => {
  renderWithProviders(<NativeWordVersion {...props} />);
  const version = await shown();

  act(() => version.session.showProvisionalOutline(outline()));

  expect(screen.getByRole('status')).toHaveTextContent(
    'Changed paragraphs are marked in the margin; finding their exact changes…'
  );
  expect(version.page.replace).toHaveBeenCalledTimes(1);
});

it('shows the revisions on the page of the version before, with their legend', async () => {
  const { container } = renderWithProviders(<NativeWordVersion {...props} />);
  const version = await shown();
  const before = fakePage();

  act(() => version.session.showRevisions(before.page, ['r1', 'r2', 'r3']));

  expect(
    screen.getByText(
      'Additions show in green, deletions struck through in red, changed formatting in orange.'
    )
  ).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('Change 1 of 3');
  await waitFor(() => expect(before.scrollTo).toHaveBeenCalledWith('r1'));
  // The page of the version before takes the saved page's place: one page shown.
  const [compared, saved] = container.querySelectorAll<HTMLElement>('.writing-native-host');
  expect(compared).not.toHaveAttribute('hidden');
  expect(compared.style.visibility).toBe('');
  expect(saved).toHaveAttribute('hidden');
});

it('never moves a page the person has taken over: « next » then goes to the first change', async () => {
  renderWithProviders(<NativeWordVersion {...props} />);
  const version = await shown();
  // The page is shown (the marking is said beside it): from then on, it is the person's.
  await screen.findByText('Finding what this version changed…');

  // The person scrolls the page before its changes are marked.
  act(() => {
    window.dispatchEvent(new Event('wheel'));
  });
  act(() => version.session.showOutline(outline()));

  expect(screen.getByRole('status')).toHaveTextContent('Change 1 of 2');
  expect(version.page.scrollIntoView).not.toHaveBeenCalled();
  await userEvent.setup().click(screen.getByRole('button', { name: 'Next change' }));
  expect(screen.getByRole('status')).toHaveTextContent('Change 1 of 2');
  expect(version.page.scrollIntoView.mock.calls.at(-1)?.[0].target.blockId).toBe('A1');
});

it('says what it knows when no paragraph changed, and when nothing could be told', async () => {
  const view = renderWithProviders(<NativeWordVersion {...props} />);
  const version = await shown();

  act(() => version.session.showOutline(outline({ marked: [], styles: true })));

  expect(
    screen.getByText(
      'No paragraph of this version changed, neither in its words nor in its formatting.'
    )
  ).toBeVisible();
  expect(screen.getByText('The document’s styles changed.')).toBeVisible();
  expect(screen.queryByRole('status')).not.toBeInTheDocument();

  // Another version whose packages could not be compared: shown as it was saved, and said so.
  view.rerender(<NativeWordVersion {...props} number={4} saved="package-4" before="package-3" />);
  await waitFor(() => expect(opened).toHaveLength(2));
  act(() => opened[1].session.showOutline(null));
  expect(
    screen.getByText(
      'This version’s changes could not be found: the page shows it as it was saved.'
    )
  ).toBeVisible();
  expect(screen.queryByText(/No paragraph of this version/)).not.toBeInTheDocument();
});

it('shows the first version alone, with nothing to walk or to say', async () => {
  opening({ phase: 'alone' });
  renderWithProviders(<NativeWordVersion {...props} number={1} before={null} />);
  const version = await shown();

  expect(version.packages.before).toBeNull();
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Next change' })).not.toBeInTheDocument();
});

it('says a page that failed to open, and opens it again on « Try again », the focus kept', async () => {
  renderWithProviders(<NativeWordVersion {...props} />);
  const version = await shown();

  act(() => version.error());

  const alert = await screen.findByRole('alert');
  expect(alert).toHaveTextContent('The Word editor could not open in this browser.');
  await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }));

  await waitFor(() => expect(opened).toHaveLength(2));
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  // « Try again » went away with the failure: the focus waits on the version, not on <body>.
  expect(document.activeElement).not.toBe(document.body);
  expect(document.activeElement).toHaveAttribute('tabindex', '-1');
  // The first session was let go when the version opened again.
  expect(version.page.page.destroy).toHaveBeenCalled();
});
