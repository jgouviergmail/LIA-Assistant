/**
 * Where each card of the home leads (owner, 2026-12-02): its icon opens its section's page.
 *
 * The table is read with the instance's verdicts (a page switched off is no door), and a card's
 * icon is a link named for where it leads — in English and in French — or a mark alone where
 * its section has no page.
 */
import { render, screen, within } from '@testing-library/react';
import { createInstance } from 'i18next';
import { I18nextProvider } from 'react-i18next';
import { describe, expect, it, vi } from 'vitest';

import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { AppConfigSeedContext, type AppConfig } from '@/hooks/useAppConfig';
import type { AgendaData, BriefingSection, CardSection } from '@/types/briefing';
import { BriefingCard } from '../BriefingCard';
import { cardPage } from '../card-pages';
import { DashboardNavigationProvider, type DashboardNavigate } from '../DashboardNavigation';

vi.unmock('react-i18next');

/** An instance whose operator turned every section the cards lead to on, or off. */
function configOffering(on: boolean): AppConfig {
  const switched = { enabled: on, family: 'work' };
  return appConfigFixture({
    features: {
      tool_approval_enabled: true,
      attachments_enabled: true,
      rag_spaces_enabled: false,
      rag_spaces_embedding_model: '',
      journals_enabled: false,
      workbench_enabled: true,
      sms_enabled: true,
      media_enabled: true,
      workboard_enabled: true,
      news_enabled: on,
    },
    capabilities: { workbench: switched, sms: switched, media: switched, workboard: switched },
  });
}

const EVERY: readonly BriefingSection[] = [
  'weather',
  'agenda',
  'mails',
  'birthdays',
  'reminders',
  'health',
  'sms',
  'for_you',
  'tasks',
  'documents',
  'workboard',
  'media',
  'news',
];

describe('cardPage', () => {
  it('leads each card the owner named to its page, in the reader’s language', () => {
    const config = configOffering(true);
    const pages = Object.fromEntries(EVERY.map(kind => [kind, cardPage(kind, 'en', config)]));

    expect(pages).toEqual({
      weather: { href: '/en/dashboard/weather', nameKey: 'navigation.weather' },
      agenda: { href: '/en/dashboard/tools/calendar', nameKey: 'workbench.tools.calendar.label' },
      mails: { href: '/en/dashboard/tools/mail', nameKey: 'workbench.tools.mail.label' },
      birthdays: null,
      reminders: { href: '/en/dashboard/tools/reminders', nameKey: 'reminders.settings.title' },
      health: { href: '/en/dashboard/health', nameKey: 'navigation.health' },
      sms: { href: '/en/dashboard/sms', nameKey: 'navigation.sms' },
      for_you: null,
      tasks: {
        href: '/en/dashboard/tools/tasks?view=timeline',
        nameKey: 'workbench.tools.tasks.label',
      },
      documents: { href: '/en/dashboard/tools/files', nameKey: 'workbench.tools.files.label' },
      workboard: { href: '/en/dashboard/workboard', nameKey: 'navigation.workboard' },
      media: { href: '/en/dashboard/media', nameKey: 'navigation.media' },
      news: { href: '/en/dashboard/news', nameKey: 'navigation.news' },
    });
  });

  it('writes the default language’s pages without a prefix', () => {
    expect(cardPage('weather', 'fr', null)).toEqual({
      href: '/dashboard/weather',
      nameKey: 'navigation.weather',
    });
  });

  it('opens no page the instance switched off, and keeps the reminders in the settings', () => {
    const config = configOffering(false);

    for (const kind of [
      'agenda',
      'mails',
      'tasks',
      'documents',
      'sms',
      'workboard',
      'media',
    ] as const) {
      expect(cardPage(kind, 'en', config)).toBeNull();
    }
    // Without the Tools, the reminders are written by hand in their settings section.
    expect(cardPage('reminders', 'en', config)?.href).toBe(
      '/en/dashboard/settings?section=reminders'
    );
    // Weather and health have no switch: always their page.
    expect(cardPage('weather', 'en', config)?.href).toBe('/en/dashboard/weather');
    expect(cardPage('health', 'en', config)?.href).toBe('/en/dashboard/health');
  });

  it('opens nothing gated before the configuration answers', () => {
    expect(cardPage('mails', 'en', null)).toBeNull();
    expect(cardPage('news', 'en', null)).toBeNull();
  });
});

function section(): CardSection<AgendaData> {
  return {
    status: 'ok',
    data: { events: [] },
    generated_at: '2026-12-02T06:00:00Z',
    error_code: null,
    error_message: null,
    from_cache: false,
    stale_generated_at: null,
    last_attempt_at: null,
  };
}

async function renderCard(
  kind: BriefingSection | undefined,
  language: 'en' | 'fr',
  config: AppConfig | null,
  onNavigate?: DashboardNavigate
) {
  const i18n = createInstance();
  await i18n.init({
    lng: language,
    resources: { en: { translation: en }, fr: { translation: fr } },
  });
  return render(
    <I18nextProvider i18n={i18n}>
      <DashboardNavigationProvider onNavigate={onNavigate}>
        <AppConfigSeedContext.Provider value={config}>
          <BriefingCard<AgendaData>
            kind={kind}
            titleKey="dashboard.briefing.cards.agenda.title"
            icon={<svg data-testid="card-glyph" />}
            tone="violet"
            section={section()}
            isRefreshing={false}
            onRefresh={vi.fn()}
            emptyStateKey="dashboard.briefing.cards.agenda.empty"
            renderContent={() => <p>content</p>}
          />
        </AppConfigSeedContext.Provider>
      </DashboardNavigationProvider>
    </I18nextProvider>
  );
}

describe('a card’s icon', () => {
  it('is a link named for the page it opens, in English and in French', async () => {
    const { unmount } = await renderCard('agenda', 'en', configOffering(true));
    const english = screen.getByRole('link', { name: 'Open the Calendar page' });
    expect(english).toHaveAttribute('href', '/en/dashboard/tools/calendar');
    expect(english).toHaveAttribute('title', 'Open the Calendar page');
    // The glyph inside stays decorative: the link has one name.
    expect(
      within(english).getByTestId('card-glyph').closest('[aria-hidden="true"]')
    ).not.toBeNull();
    unmount();

    await renderCard('agenda', 'fr', configOffering(true));
    expect(screen.getByRole('link', { name: 'Ouvrir la page Agenda' })).toHaveAttribute(
      'href',
      '/dashboard/tools/calendar'
    );
  });

  it('stays a mark where the section has no page here', async () => {
    await renderCard('agenda', 'en', configOffering(false));

    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.getByTestId('card-glyph').closest('[aria-hidden="true"]')).not.toBeNull();
  });

  it('stays a mark on a card that names no kind', async () => {
    await renderCard(undefined, 'en', configOffering(true));

    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });

  it('in the World, says at its corner a page that leaves it, and opens one it holds', async () => {
    const onNavigate = vi.fn(() => true);
    const { unmount } = await renderCard('weather', 'en', configOffering(true), onNavigate);
    // jsdom draws no style sheet: the departure's hidden sentence (a block in a browser, the
    // `sr-only` being absolute) runs on from the link's words here.
    const leaving = screen.getByRole('link', { name: /^Open the Weather page/ });
    expect(leaving).toHaveAccessibleName(
      new RegExp(`^Open the Weather page\\s?${en.world.dashboard.leaves_world}$`)
    );
    expect(leaving.querySelector('svg.absolute')).not.toBeNull();
    unmount();

    // The workboard opens inside the World: no departure is said.
    await renderCard('workboard', 'en', configOffering(true), onNavigate);
    const staying = screen.getByRole('link', { name: 'Open the Workboard page' });
    staying.click();
    expect(onNavigate).toHaveBeenCalledWith(expect.objectContaining({ kind: 'workboard' }));
  });
});
