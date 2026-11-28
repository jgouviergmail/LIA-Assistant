/**
 * « Mes fichiers générés » (ADR-279).
 *
 * What the section owes a person, and what it must never claim:
 *
 * - three galleries, ONE mounted at a time — three fetching at once would open
 *   three pages nobody is looking at;
 * - the EXACT total and the bytes behind it, over the whole filtered set and
 *   never over the page (ADR-185);
 * - every expiry STATED on its card, because a file that vanishes with nothing
 *   said is the defect that notice exists for;
 * - a bulk delete that reports what it removed AND what it skipped.
 */

import { describe, expect, it, vi, beforeEach } from 'vitest';

import { act, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { authenticatedSession } from '@/__tests__/auth-fixture';
import { GeneratedAssetsSettings } from '@/components/settings/GeneratedAssetsSettings';
import { ApiError } from '@/lib/api-client';
import type { GeneratedAsset, GeneratedAssetKeepUsage } from '@/types/generated-assets';
import type { WritingSnapshot } from '@/types/writing';

const gallery = vi.hoisted(() => ({
  items: [] as GeneratedAsset[],
  total: 0,
  totalBytes: 0,
  page: 1,
  totalPages: 1,
  firstLoad: false,
  loading: false,
  error: null as Error | null,
  keep: null as GeneratedAssetKeepUsage | null,
  calls: [] as unknown[],
}));
vi.mock('@/hooks/useGeneratedAssets', () => ({
  GALLERY_PAGE_SIZE: 24,
  useGeneratedAssets: (family: string, filters: unknown, enabled: boolean) => {
    gallery.calls.push({ family, filters, enabled });
    return { ...gallery, setPage: vi.fn(), refetch: vi.fn() };
  },
}));

const mutate = vi.hoisted(() => vi.fn<(endpoint: string, data?: unknown) => Promise<unknown>>());
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: () => ({ mutate, loading: false, error: null }),
}));
const account = vi.hoisted(() => ({ id: 'owner' }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => authenticatedSession(account.id) }));
const media = vi.hoisted(() => ({ wide: true }));
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => media.wide }));
// The confirmation is a dialog of its own; this suite is about what the
// section CLAIMS once the person said yes.
vi.mock('@/components/ui/use-confirm', () => ({
  useConfirm: () => ({ confirm: async () => true, confirmDialog: null }),
}));

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }));
vi.mock('sonner', () => ({ toast }));

// The fourth tab (ADR-282) follows the instance flag; its list has its own suite.
const config = vi.hoisted(() => ({ bookmarks: false, peers: false, writing: false, docx: false }));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: {
        bookmarks_enabled: config.bookmarks,
        peers_enabled: config.peers,
        writing_enabled: config.writing,
        writing_docx_enabled: config.docx,
      },
    },
    loading: false,
    error: null,
  }),
}));
const navigation = vi.hoisted(() => ({ search: '', push: vi.fn<(href: string) => void>() }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: navigation.push, replace: vi.fn() }),
  usePathname: () => '/',
  useSearchParams: () => new URLSearchParams(navigation.search),
}));
const bookmarkList = vi.hoisted(() => ({ mounted: 0 }));
vi.mock('@/components/settings/generated-assets/BookmarkList', () => ({
  BookmarkList: () => {
    bookmarkList.mounted += 1;
    return <div data-testid="bookmark-list" />;
  },
}));

function asset(over: Partial<GeneratedAsset> = {}): GeneratedAsset {
  return {
    id: 'a1b2c3d4-0000-4000-8000-000000000001',
    title: 'Coucher de soleil',
    original_filename: 'generated_sunset.png',
    mime_type: 'image/png',
    file_size: 2048,
    origin: 'generated_image',
    conversation_id: null,
    created_at: '2026-09-10T08:00:00Z',
    expires_at: '2026-09-11T08:00:00Z',
    shared_by_name: null,
    ...over,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mutate.mockReset();
  account.id = 'owner';
  media.wide = true;
  config.bookmarks = false;
  config.peers = false;
  config.writing = false;
  config.docx = false;
  navigation.search = '';
  bookmarkList.mounted = 0;
  gallery.items = [];
  gallery.total = 0;
  gallery.totalBytes = 0;
  gallery.error = null;
  gallery.firstLoad = false;
  gallery.keep = null;
  gallery.calls = [];
});

describe('opening a generated document in Writing', () => {
  const wordMime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
  const source = asset({
    title: 'Notes',
    original_filename: 'notes.md',
    mime_type: 'text/markdown',
    origin: 'generated_document',
  });
  const draft: WritingSnapshot = {
    document: {
      id: '0a023551-fa03-4cd8-ba25-53bed38500a8',
      title: 'Notes',
      format: 'md',
      revision: 1,
      created_at: source.created_at,
      updated_at: source.created_at,
      archived: false,
      has_original: false,
    },
    text: '# Notes',
  };

  beforeEach(() => {
    config.writing = true;
    gallery.items = [source];
    gallery.total = 1;
  });

  it.each([
    { filename: 'notes.md', mime: 'text/markdown', writing: false, docx: true, offered: false },
    { filename: 'notes.md', mime: 'text/markdown', writing: true, docx: false, offered: true },
    { filename: 'notes.docx', mime: wordMime, writing: true, docx: false, offered: false },
    { filename: 'notes.docx', mime: wordMime, writing: true, docx: true, offered: true },
    { filename: 'notes.pdf', mime: 'application/pdf', writing: true, docx: true, offered: false },
  ])(
    'honors Writing=$writing and DOCX=$docx for $filename',
    ({ filename, mime, writing, docx, offered }) => {
      config.writing = writing;
      config.docx = docx;
      gallery.items = [{ ...source, original_filename: filename, mime_type: mime }];

      renderWithProviders(<GeneratedAssetsSettings lng="fr" initialTab="documents" />);

      expect(!!screen.queryByRole('button', { name: 'writing.openGenerated' })).toBe(offered);
      expect(screen.getByRole('link', { name: 'settings.generated_assets.open' })).toBeVisible();
    }
  );

  it('retries a lost response with the same command and opens the resulting draft', async () => {
    mutate.mockRejectedValueOnce(new Error('Connection lost')).mockResolvedValueOnce(draft);
    const { user } = renderWithProviders(
      <GeneratedAssetsSettings lng="fr" initialTab="documents" />
    );
    const button = screen.getByRole('button', { name: 'writing.openGenerated' });

    await user.click(button);
    expect(navigation.push).not.toHaveBeenCalled();
    // A lost answer is a failed import, never a verdict on the file's format.
    expect(toast.error).toHaveBeenCalledWith('writing.sourceRefusal.importFailed');
    expect(mutate).toHaveBeenNthCalledWith(1, '/writing/from-generated', {
      command_id: expect.stringMatching(/^[a-f0-9-]{36}$/),
      attachment_id: source.id,
    });

    await user.click(button);
    expect(mutate.mock.calls[1]).toEqual(mutate.mock.calls[0]);
    expect(navigation.push).toHaveBeenCalledExactlyOnceWith(
      `/fr/dashboard/writing/${draft.document.id}`
    );
  });

  it('says a full library, not a broken file, when the copy reaches the document ceiling', async () => {
    mutate.mockRejectedValueOnce(
      new ApiError('refused', 429, { detail: { error_code: 'writing_document_quota' } })
    );
    const { user } = renderWithProviders(
      <GeneratedAssetsSettings lng="fr" initialTab="documents" />
    );

    await user.click(screen.getByRole('button', { name: 'writing.openGenerated' }));

    expect(toast.error).toHaveBeenCalledExactlyOnceWith('writing.sourceRefusal.documentLimit');
    expect(navigation.push).not.toHaveBeenCalled();
  });

  it('does not open a prior account’s draft after a switch', async () => {
    const pending = Promise.withResolvers<WritingSnapshot>();
    mutate.mockReturnValueOnce(pending.promise);
    const page = <GeneratedAssetsSettings lng="fr" initialTab="documents" />;
    const { user, rerender } = renderWithProviders(page);
    await user.click(screen.getByRole('button', { name: 'writing.openGenerated' }));
    expect(mutate).toHaveBeenCalledOnce();

    account.id = 'next-owner';
    rerender(<GeneratedAssetsSettings lng="fr" initialTab="documents" />);
    await act(async () => pending.resolve(draft));

    expect(navigation.push).not.toHaveBeenCalled();
  });
});

describe('the three galleries', () => {
  it('offers images, documents and screenshots', () => {
    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    for (const family of ['images', 'documents', 'screenshots']) {
      expect(screen.getByRole('tab', { name: new RegExp(`family.${family}`) })).toBeInTheDocument();
    }
  });

  it('mounts ONE at a time — three would open three pages nobody looks at', () => {
    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(gallery.calls).toHaveLength(1);
    expect(gallery.calls[0]).toMatchObject({ family: 'images' });
  });
});

describe('what a gallery states', () => {
  it('names the EXACT total and the bytes behind it', () => {
    gallery.items = [asset()];
    gallery.total = 137;
    gallery.totalBytes = 5_242_880;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    // The figures come from the payload's aggregates, never from the rows on
    // screen: a page of 24 must not report « 24 files » (ADR-185).
    expect(screen.getByText(/settings.generated_assets.total/)).toBeInTheDocument();
    expect(screen.getByText(/5 MB|5\.0 MB|5 Mo/)).toBeInTheDocument();
  });

  it('states every deadline on its card', () => {
    gallery.items = [asset()];
    gallery.total = 1;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.getByText(/settings.generated_assets.expires_at/)).toBeInTheDocument();
  });

  it('names a file by its title, not by the uuid on disk', () => {
    gallery.items = [asset({ title: 'Coucher de soleil' })];
    gallery.total = 1;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.getByText('Coucher de soleil')).toBeInTheDocument();
  });

  it('shows a thumbnail WHOLE rather than cropping it to a uniform tile', () => {
    // Reported 2026-09-10: a portrait image came back cropped in the gallery.
    // `object-cover` fills a fixed tile by cutting whatever does not fit — on a
    // thumbnail whose whole job is « is this the file I am looking for? », the
    // part it cuts is exactly the part that answers the question. `object-contain`
    // keeps the source ratio and letterboxes instead; the tile stays uniform, so
    // the grid does not become a masonry.
    gallery.items = [asset()];
    gallery.total = 1;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    const thumbnail = screen.getByRole('img');
    expect(thumbnail.className).toContain('object-contain');
    expect(thumbnail.className).not.toContain('object-cover');
  });

  it('marks a document with its type where an image shows its thumbnail', () => {
    // ADR-279 says a card carries « the preview, or the mark of its type ». It
    // carried the preview and, for everything else, NOTHING: a document card
    // was text alone, shorter than its neighbours, and the grid went ragged.
    gallery.items = [
      asset({ id: 'doc-1', mime_type: 'application/pdf', original_filename: 'bilan.pdf' }),
    ];
    gallery.total = 1;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    const mark = screen.getByTestId('generated-asset-typemark');
    // Same height as a thumbnail, so a mixed page keeps one rhythm.
    expect(mark.parentElement?.className).toContain('h-36');
  });

  it('makes the card its own door: ONE open link, no separate « Open » button', () => {
    // Owner request 2026-09-25: a clickable card beside an « Open » button said
    // the same thing twice — and a screen reader listed each file three times
    // (thumbnail, type mark, button). The title is the one link; the card
    // around it is clickable through its stretched pseudo-element.
    gallery.items = [
      asset({ id: 'doc-1', mime_type: 'application/pdf', original_filename: 'bilan.pdf' }),
    ];
    gallery.total = 1;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    const card = screen.getByTestId('generated-asset-card');
    const links = within(card).getAllByRole('link');
    const openLinks = links.filter(
      link => link.getAttribute('aria-label') === 'settings.generated_assets.open'
    );
    expect(openLinks).toHaveLength(1);
    expect(openLinks[0]).toHaveAttribute('href', expect.stringContaining('/attachments/doc-1'));
    expect(openLinks[0]).toHaveAttribute('target', '_blank');
    expect(within(card).queryByText('settings.generated_assets.open_short')).toBeNull();
    // The only other link is the download; the type mark is no longer one.
    expect(links).toHaveLength(2);
    expect(screen.getByTestId('generated-asset-typemark').tagName).toBe('DIV');
  });

  it('says « nothing yet » differently from « no match »', () => {
    gallery.total = 0;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.getByText(/empty.images_title/)).toBeInTheDocument();
  });

  it('says so when the listing could not be read', () => {
    gallery.error = new Error('boom');

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.getByText(/load_error/)).toBeInTheDocument();
  });
});

describe('deleting a selection', () => {
  it('reports what went AND what was already gone', async () => {
    gallery.items = [asset(), asset({ id: 'a1b2c3d4-0000-4000-8000-000000000002' })];
    gallery.total = 2;
    mutate.mockResolvedValue({
      deleted: ['a1b2c3d4-0000-4000-8000-000000000001'],
      skipped: ['a1b2c3d4-0000-4000-8000-000000000002'],
    });

    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);
    await user.click(screen.getAllByRole('checkbox')[0]);
    await user.click(screen.getByRole('button', { name: /delete_selected/ }));

    await waitFor(() => expect(mutate).toHaveBeenCalled());
    // A file the cleanup removed between the listing and the click is skipped,
    // never counted as deleted (ADR-185).
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(toast.info).toHaveBeenCalled();
  });

  it('offers no bulk action while nothing is selected', () => {
    gallery.items = [asset()];
    gallery.total = 1;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.queryByRole('button', { name: /delete_selected/ })).not.toBeInTheDocument();
  });
});

describe('keeping a file past its deadline (ADR-319)', () => {
  const KEEP_ON: GeneratedAssetKeepUsage = {
    kept_files: 1,
    kept_bytes: 2048,
    max_files: 100,
    max_bytes: 500 * 1024 * 1024,
  };
  const SECOND = 'a1b2c3d4-0000-4000-8000-000000000002';

  it('communicates retention through the pressed pin without a repeated lifetime sentence', () => {
    gallery.items = [asset({ expires_at: null })];
    gallery.total = 1;
    gallery.keep = KEEP_ON;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.queryByText('settings.generated_assets.kept_line')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'settings.generated_assets.keep' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(screen.queryByText(/settings.generated_assets.expires_at/)).not.toBeInTheDocument();
  });

  it('keeps a file with one pin whose name stays the same in both states', async () => {
    gallery.items = [asset()];
    gallery.total = 1;
    gallery.keep = KEEP_ON;
    mutate.mockResolvedValue({ updated: [asset().id], skipped: [], keep: KEEP_ON });

    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);
    const pin = screen.getByRole('button', { name: 'settings.generated_assets.keep' });
    expect(pin).toHaveAttribute('aria-pressed', 'false');
    await user.click(pin);

    await waitFor(() =>
      expect(mutate).toHaveBeenCalledWith('/generated-assets/keep', {
        ids: [asset().id],
        kept: true,
      })
    );
    expect(toast.success).toHaveBeenCalled();
  });

  it('releases a kept file from the same pin', async () => {
    gallery.items = [asset({ expires_at: null })];
    gallery.total = 1;
    gallery.keep = KEEP_ON;
    mutate.mockResolvedValue({ updated: [asset().id], skipped: [], keep: KEEP_ON });

    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);
    const pin = screen.getByRole('button', { name: 'settings.generated_assets.keep' });
    expect(pin).toHaveAttribute('aria-pressed', 'true');
    await user.click(pin);

    await waitFor(() =>
      expect(mutate).toHaveBeenCalledWith('/generated-assets/keep', {
        ids: [asset().id],
        kept: false,
      })
    );
  });

  it('states the ceilings before a click is refused', () => {
    gallery.items = [asset()];
    gallery.total = 1;
    gallery.keep = KEEP_ON;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.getByTestId('generated-assets-keep-usage')).toHaveTextContent(
      'settings.generated_assets.keep_usage'
    );
  });

  it('offers no pin when keeping is off — but a kept file can still be released', () => {
    gallery.items = [asset(), asset({ id: SECOND, expires_at: null })];
    gallery.total = 2;
    gallery.keep = { ...KEEP_ON, max_files: 0 };

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    const pins = screen.getAllByRole('button', { name: 'settings.generated_assets.keep' });
    expect(pins).toHaveLength(1);
    expect(pins[0]).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByTestId('generated-assets-keep-usage')).not.toBeInTheDocument();
  });

  it("shows the server's own sentence when a ceiling refuses", async () => {
    gallery.items = [asset()];
    gallery.total = 1;
    gallery.keep = KEEP_ON;
    mutate.mockRejectedValue(new ApiError('conflict', 409, { detail: 'Limite atteinte' }));

    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);
    await user.click(screen.getByRole('button', { name: 'settings.generated_assets.keep' }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Limite atteinte'));
  });

  it('keeps and releases a selection, each action taking only its own files', async () => {
    gallery.items = [asset(), asset({ id: SECOND, expires_at: null })];
    gallery.total = 2;
    gallery.keep = KEEP_ON;
    mutate.mockResolvedValue({ updated: [asset().id], skipped: [], keep: KEEP_ON });

    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);
    const boxes = screen.getAllByRole('checkbox', { name: 'settings.generated_assets.select' });
    for (const box of boxes) await user.click(box);
    expect(
      screen.getByRole('button', { name: /settings.generated_assets.release_selected/ })
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole('button', { name: /settings.generated_assets.keep_selected/ })
    );

    await waitFor(() =>
      expect(mutate).toHaveBeenCalledWith('/generated-assets/keep', {
        ids: [asset().id],
        kept: true,
      })
    );
  });
});

describe('a refused mutation says so', () => {
  it('a bulk delete that fails is reported, never an unhandled rejection', async () => {
    // `useApiMutation` REJECTS on failure; the section used to test the
    // result for null, so a refused delete surfaced nothing at all.
    gallery.items = [asset()];
    gallery.total = 1;
    mutate.mockRejectedValue(new Error('boom'));

    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);
    await user.click(screen.getByRole('checkbox', { name: 'settings.generated_assets.select' }));
    await user.click(screen.getByRole('button', { name: /delete_selected/ }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('common.error'));
  });

  it('a single delete that fails is reported too', async () => {
    gallery.items = [asset()];
    gallery.total = 1;
    mutate.mockRejectedValue(new Error('boom'));

    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);
    await user.click(screen.getByRole('button', { name: 'settings.generated_assets.delete' }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('common.error'));
  });
});

describe('on a phone', () => {
  it('folds the filters and says what they hold', async () => {
    media.wide = false;
    gallery.items = [asset()];
    gallery.total = 1;

    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    // Folded, the controls are UNMOUNTED — not merely hidden — so the reader
    // sees their files first. What the block holds is readable without opening
    // it, which is the whole point of folding it.
    expect(screen.queryByLabelText(/filters.search/)).not.toBeInTheDocument();
    expect(screen.getByText(/filters.none/)).toBeInTheDocument();

    await user.click(screen.getByText(/filters.title/));
    expect(screen.getByLabelText(/filters.search/)).toBeInTheDocument();
  });

  it('names the narrowings in the summary rather than a bare count', async () => {
    media.wide = false;
    gallery.items = [asset()];
    gallery.total = 1;

    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);
    await user.click(screen.getByText(/filters.title/));
    await user.type(screen.getByLabelText(/filters.search/), 'bilan');

    // The needle IS the information: « Search » would name the field and say
    // nothing about what the reader is looking at.
    await waitFor(() => expect(screen.getByText(/bilan/)).toBeInTheDocument());
  });

  it('keeps the filters open on a wide screen — nothing to unfold', () => {
    gallery.items = [asset()];
    gallery.total = 1;

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.getByLabelText(/filters.search/)).toBeInTheDocument();
  });
});

describe('an image shared with a connection (ADR-316)', () => {
  it('says who shared a received copy', () => {
    gallery.items = [asset({ shared_by_name: 'Gérard Dupont' })];
    gallery.total = 1;
    renderWithProviders(<GeneratedAssetsSettings lng="en" />);

    expect(screen.getByTestId('generated-asset-shared-by')).toBeInTheDocument();
  });

  it('offers the share action only where the instance offers connections', () => {
    gallery.items = [asset()];
    gallery.total = 1;
    config.peers = false;
    const { unmount } = renderWithProviders(<GeneratedAssetsSettings lng="en" />);
    expect(
      screen.queryByRole('button', { name: 'settings.generated_assets.share' })
    ).not.toBeInTheDocument();
    unmount();

    config.peers = true;
    renderWithProviders(<GeneratedAssetsSettings lng="en" />);
    expect(
      screen.getByRole('button', { name: 'settings.generated_assets.share' })
    ).toBeInTheDocument();
  });
});

describe('the bookmarks tab (ADR-282)', () => {
  it('is absent when the instance does not offer bookmarks', () => {
    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.queryByTestId('bookmarks-tab')).not.toBeInTheDocument();
    expect(screen.getAllByRole('tab')).toHaveLength(3);
  });

  it('is the fourth tab when it does, and mounts its list only once opened', async () => {
    config.bookmarks = true;
    const { user } = renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.getAllByRole('tab')).toHaveLength(4);
    expect(bookmarkList.mounted).toBe(0);

    await user.click(screen.getByTestId('bookmarks-tab'));

    await waitFor(() => expect(screen.getByTestId('bookmark-list')).toBeInTheDocument());
    // The gallery that was open is gone with its tab — one list at a time.
    expect(gallery.calls.at(-1)).toMatchObject({ enabled: true });
  });

  it('opens straight on the bookmarks when the URL asks for that tab', () => {
    // The capability map sends a reader here with `?tab=bookmarks`.
    config.bookmarks = true;
    navigation.search = 'section=generated-assets&tab=bookmarks';

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.getByTestId('bookmark-list')).toBeInTheDocument();
    expect(gallery.calls).toHaveLength(0);
  });

  it('ignores a requested tab the instance does not offer', () => {
    navigation.search = 'tab=bookmarks';

    renderWithProviders(<GeneratedAssetsSettings lng="fr" />);

    expect(screen.queryByTestId('bookmark-list')).not.toBeInTheDocument();
    expect(gallery.calls[0]).toMatchObject({ family: 'images' });
  });
});

describe('explicit embedded gallery entry', () => {
  it.each(['images', 'documents', 'screenshots'] as const)(
    'opens %s instead of an unrelated URL tab',
    family => {
      navigation.search = 'tab=bookmarks';
      config.bookmarks = true;
      renderWithProviders(<GeneratedAssetsSettings lng="fr" initialTab={family} />);
      expect(screen.getByRole('tab', { name: new RegExp('family.' + family) })).toHaveAttribute(
        'data-state',
        'active'
      );
      expect(gallery.calls).toHaveLength(1);
      expect(gallery.calls[0]).toMatchObject({ family });
      expect(bookmarkList.mounted).toBe(0);
    }
  );
  it('opens the explicitly requested bookmarks without fetching an image gallery', () => {
    config.bookmarks = true;
    renderWithProviders(<GeneratedAssetsSettings lng="fr" initialTab="bookmarks" />);
    expect(screen.getByTestId('bookmark-list')).toBeVisible();
    expect(gallery.calls).toHaveLength(0);
  });
});
