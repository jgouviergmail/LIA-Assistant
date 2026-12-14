/**
 * A page behind its server says so, drawn by the real toaster with the real copy.
 *
 * The notice stays until the person answers it, offers the reload under a
 * translated name, never takes the focus from where they are typing, and the page
 * is reloaded by their click alone: a reload nobody asked for costs what was
 * being typed.
 */

import { act, screen, within } from '@testing-library/react';
import { createInstance } from 'i18next';
import { I18nextProvider, initReactI18next } from 'react-i18next';
import { toast } from 'sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '@/__tests__/test-utils';
import { dismissAllToasts } from '@/__tests__/toasts';
import { PageFreshnessWatch } from '@/components/PageFreshnessWatch';
import { Toaster } from '@/components/ui/toaster';

import en from '../../../locales/en/translation.json';
import fr from '../../../locales/fr/translation.json';

vi.mock('react-i18next', async importOriginal => importOriginal<typeof import('react-i18next')>());

/** The freshness door, faithful to its contract and driven by the test. */
const freshness = vi.hoisted(() => {
  const listeners = new Set<() => void>();
  return {
    listeners,
    checkPageFreshness: vi.fn(async () => false),
    reloadPage: vi.fn(),
    onStalePage: vi.fn((listener: () => void) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    }),
  };
});
vi.mock('@/lib/page-freshness', () => ({
  checkPageFreshness: freshness.checkPageFreshness,
  onStalePage: freshness.onStalePage,
  reloadPage: freshness.reloadPage,
}));

async function translations(language: 'en' | 'fr') {
  const i18n = createInstance();
  await i18n.use(initReactI18next).init({
    lng: language,
    fallbackLng: false,
    resources: { en: { translation: en }, fr: { translation: fr } },
    interpolation: { escapeValue: false },
  });
  return i18n;
}

function tabBecomes(state: DocumentVisibilityState): void {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state });
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'));
  });
}

function pageIsFoundStale(): void {
  act(() => {
    for (const listener of [...freshness.listeners]) listener();
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  freshness.listeners.clear();
});

afterEach(async () => {
  // The notice stays until it is answered: it must not outlive the test that raised it,
  // nor its removal the test file.
  await dismissAllToasts();
  Reflect.deleteProperty(document, 'visibilityState');
});

describe('a page behind its server', () => {
  it.each([
    {
      language: 'en' as const,
      title: 'A new version of LIA is available',
      reload: 'Reload',
    },
    {
      language: 'fr' as const,
      title: 'Une nouvelle version de LIA est disponible',
      reload: 'Recharger',
    },
  ])('says so in $language, keeps the focus and reloads on the click alone', async sample => {
    const i18n = await translations(sample.language);
    const { user } = renderWithProviders(
      <I18nextProvider i18n={i18n}>
        <input aria-label="composer" />
        <PageFreshnessWatch />
        <Toaster />
      </I18nextProvider>
    );
    const composer = screen.getByRole('textbox', { name: 'composer' });
    composer.focus();

    pageIsFoundStale();

    const notice = (await screen.findByText(sample.title)).closest('li');
    expect(notice).not.toBeNull();
    const reload = within(notice as HTMLElement).getByRole('button', { name: sample.reload });
    expect(composer).toHaveFocus();
    expect(freshness.reloadPage).not.toHaveBeenCalled();

    await user.click(reload);

    expect(freshness.reloadPage).toHaveBeenCalledTimes(1);
  });

  it('stays until it is answered, where an ordinary notice leaves by itself', async () => {
    vi.useFakeTimers();
    try {
      const i18n = await translations('en');
      renderWithProviders(
        <I18nextProvider i18n={i18n}>
          <PageFreshnessWatch />
          <Toaster />
        </I18nextProvider>
      );

      pageIsFoundStale();
      act(() => {
        toast('an ordinary notice');
        // The toaster draws on its next tick.
        vi.advanceTimersByTime(100);
      });
      expect(screen.getByText('an ordinary notice')).toBeInTheDocument();
      expect(screen.getByText('A new version of LIA is available')).toBeInTheDocument();
      act(() => {
        vi.advanceTimersByTime(10 * 60_000);
      });

      // The control proves the clock drives the toaster: only the stale-page notice is left.
      expect(screen.queryByText('an ordinary notice')).toBeNull();
      expect(screen.getByText('A new version of LIA is available')).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('says it once, however many times the page is found stale', async () => {
    const i18n = await translations('en');
    renderWithProviders(
      <I18nextProvider i18n={i18n}>
        <PageFreshnessWatch />
        <Toaster />
      </I18nextProvider>
    );

    pageIsFoundStale();
    pageIsFoundStale();

    await screen.findByText('A new version of LIA is available');
    expect(screen.getAllByRole('button', { name: 'Reload' })).toHaveLength(1);
  });

  it('asks when the person comes back to the tab, never when they leave it', async () => {
    const i18n = await translations('en');
    renderWithProviders(
      <I18nextProvider i18n={i18n}>
        <PageFreshnessWatch />
      </I18nextProvider>
    );
    expect(freshness.checkPageFreshness).not.toHaveBeenCalled();

    tabBecomes('hidden');
    expect(freshness.checkPageFreshness).not.toHaveBeenCalled();

    tabBecomes('visible');
    expect(freshness.checkPageFreshness).toHaveBeenCalledTimes(1);
  });

  it('stops listening and asking once it is gone', async () => {
    const i18n = await translations('en');
    const { unmount } = renderWithProviders(
      <I18nextProvider i18n={i18n}>
        <PageFreshnessWatch />
      </I18nextProvider>
    );
    expect(freshness.listeners.size).toBe(1);

    unmount();
    tabBecomes('visible');

    expect(freshness.listeners.size).toBe(0);
    expect(freshness.checkPageFreshness).not.toHaveBeenCalled();
  });
});
