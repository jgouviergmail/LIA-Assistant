/** A chapter: what it opens, what it lets try, and what it keeps silent about. */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { faqSectionAnchor } from '@/components/faq/faq-sections';
import { AppConfigSeedContext, type AppConfig } from '@/hooks/useAppConfig';
import type { useCapabilities } from '@/hooks/useCapabilities';
import { resolveGuideText } from '@/lib/user-guide/references';
import type { GuideChapterView } from '@/lib/user-guide/view';

import { GuideChapter } from '../GuideChapter';
import { t } from './french';

vi.mock('@/i18n/client', () => import('./french'));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'u1', is_superuser: false } }),
}));

type Capabilities = Pick<ReturnType<typeof useCapabilities>, 'nodes' | 'error'>;
const { capabilities, openChat } = vi.hoisted(() => ({
  capabilities: { current: { nodes: undefined, error: null } as Capabilities },
  openChat: vi.fn(),
}));
vi.mock('@/hooks/useCapabilities', () => ({ useCapabilities: () => capabilities.current }));
vi.mock('@/lib/chat-deep-link', () => ({ openChatDeepLink: (href: string) => openChat(href) }));

const rich = (text: string) => resolveGuideText(text, key => t(key));

const VIEW: GuideChapterView = {
  id: 'documents',
  group: 'create',
  title: 'Interroger tes documents',
  promise: 'La réponse vient de tes fichiers.',
  cases: [
    { title: 'Retrouver une clause', say: 'Que dit mon contrat ?', then: rich('LIA cherche.') },
    { title: 'Ranger', say: null, then: rich('Crée un espace dans [[page:spaces]].') },
  ],
  steps: [
    { title: 'Relie un dossier', text: rich('Passe par [[setting:connectors]].') },
    { title: 'Ouvre tes espaces', text: rich('Ils sont dans [[page:spaces]].') },
  ],
  settings: [
    {
      token: 'connectors',
      title: 'Mes connexions',
      path: 'Réglages › Fonctionnalités',
      why: 'Pour suivre un dossier entier.',
      required: false,
      keywords: '',
    },
  ],
  tips: [rich('Un espace ciblé répond mieux.')],
  scene: { files: ['Bail.docx', 'Contrat.pdf'], ask: ['Une fuite ?'], answer: ['Appelle.'] },
  faq: [{ section: 'rag_spaces', title: 'Espaces de connaissances' }],
};

function render(config: AppConfig | null = null) {
  return renderWithProviders(
    <AppConfigSeedContext value={config}>
      <GuideChapter lng="fr" view={VIEW} />
    </AppConfigSeedContext>
  );
}

const section = (key: string) => screen.queryByRole('region', { name: t(key) });

beforeEach(() => {
  openChat.mockClear();
  capabilities.current = { nodes: undefined, error: null };
});

describe('a chapter of the guide', () => {
  it('leads to the page it teaches, to each setting it names and to the help', () => {
    render();

    const open = t('user_guide.open', { place: t('navigation.spaces') });
    expect(screen.getByRole('link', { name: open })).toHaveAttribute(
      'href',
      '/fr/dashboard/spaces'
    );
    const steps = section('user_guide.chapter.steps');
    if (!steps) throw new Error('the steps are not drawn');
    expect(
      within(steps)
        .getAllByRole('link')
        .map(link => link.getAttribute('href'))
    ).toEqual([expect.stringMatching(/settings.*connectors/), '/fr/dashboard/spaces']);
    expect(screen.getByRole('link', { name: 'Espaces de connaissances' })).toHaveAttribute(
      'href',
      `/fr/dashboard/faq#${faqSectionAnchor('rag_spaces')}`
    );
  });

  it('writes the sentence in the chat, without sending it', async () => {
    const { user } = render();

    // One example only: a case without a sentence offers nothing to try.
    await user.click(screen.getByRole('button', { name: /Que dit mon contrat \?/ }));

    expect(openChat).toHaveBeenCalledWith(
      `/fr/dashboard/chat?draft=${encodeURIComponent('Que dit mon contrat ?')}`
    );
  });

  it('never teaches a page this instance does not offer', () => {
    render(appConfigFixture({ features: { rag_spaces_enabled: false } }));

    const doors = screen.getAllByRole('link').map(link => link.getAttribute('href'));
    expect(doors).not.toContain('/fr/dashboard/spaces');
    expect(screen.queryByText('Ranger')).not.toBeInTheDocument();
    expect(screen.queryByText('Ouvre tes espaces')).not.toBeInTheDocument();
    // What does not depend on it stays, and the setting becomes the chapter's door.
    expect(screen.getByText('Retrouver une clause')).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: t('user_guide.open', { place: 'Mes connexions' }) })
    ).toBeInTheDocument();
  });

  it('says what a setting holds, and nothing when that is not known', () => {
    const { unmount } = render();
    const settings = () => within(section('user_guide.chapter.settings')!);
    expect(settings().queryByText(t('capabilities.state_dormant'))).not.toBeInTheDocument();
    unmount();

    capabilities.current = {
      nodes: [{ key: 'connectors', active: false, detail: 0 }],
      error: null,
    };
    render();
    expect(settings().getByText(t('capabilities.state_dormant'))).toBeInTheDocument();
  });

  it('shows no figure from a read that failed', () => {
    capabilities.current = {
      nodes: [{ key: 'connectors', active: true, detail: 3 }],
      error: new Error('offline'),
    };
    render();
    expect(
      screen.queryByText(t('capabilities.state_active', { count: 3 }))
    ).not.toBeInTheDocument();
  });
});

describe('its illustration', () => {
  it('is a picture: silent, out of the way of the keyboard, played again on demand', async () => {
    const { user, container } = render();
    const stage = container.querySelector('.guide-scene');

    expect(stage).toHaveAttribute('aria-hidden', 'true');
    expect(stage?.querySelectorAll('a, button, input, [tabindex]')).toHaveLength(0);
    expect(stage).toHaveTextContent('Bail.docx');

    // Fresh nodes are what plays the animations again.
    const before = stage?.firstElementChild;
    await user.click(screen.getByRole('button', { name: t('user_guide.scene.replay') }));
    expect(stage?.firstElementChild).not.toBe(before);
    expect(stage).toHaveTextContent('Bail.docx');
  });
});
