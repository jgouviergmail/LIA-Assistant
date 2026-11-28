/** HTTP failures preserve the private session and offer an explicit, safe way back. */
import { afterEach, expect, it, vi } from 'vitest';
import { act, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { authenticatedSession } from '@/__tests__/auth-fixture';
import { AuthContext } from '@/lib/auth';
import {
  COFFEE_CARD,
  ITALIAN_QUARTER,
  LANGUAGE_CATALOG,
  languageAttempt,
  learner,
  reviewQueue,
} from '../../../../e2e/fixtures/language-data';
import { theatreWorkspace } from '../../../../e2e/fixtures/training';
import { LanguageWorkspace } from '../LanguageWorkspace';
import type { TrainingEvidence } from '@/types/training';
import { LanguageDraftProvider } from '../LanguageDraftProvider';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const i18n = createInstance();
  await i18n.init({ lng: 'en', fallbackLng: false, resources: {} });
  const translation = { t: i18n.t.bind(i18n), i18n, ready: true };
  return { useTranslation: () => translation };
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it('preserves an Italian reply across a failed reread and retries only that read', async () => {
  const current = languageAttempt({ phase: 'practising', card: COFFEE_CARD });
  const state = { ...theatreWorkspace(current), active_attempts: { it: current.id } };
  let unavailable = false;
  const calls: string[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof globalThis.fetch>().mockImplementation(async (input, init) => {
      const path = new URL(String(input), 'http://test.local').pathname;
      const method = init?.method ?? 'GET';
      calls.push(method + ' ' + path);
      if (method === 'GET') {
        if (path.endsWith('/language/catalog')) return Response.json(LANGUAGE_CATALOG);
        if (path.endsWith('/language/learners'))
          return Response.json({ learners: [learner()], goals_chars: 600 });
        if (path.endsWith('/language/quarter')) return Response.json(ITALIAN_QUARTER);
        if (path.endsWith('/language/review-queue')) return Response.json(reviewQueue());
        if (path.endsWith('/training/language')) return Response.json(state);
        if (path.endsWith('/training/attempts/' + current.id))
          return Response.json(unavailable ? { detail: 'controlled unavailable' } : current, {
            status: unavailable ? 503 : 200,
          });
      }
      throw new Error(`Unexpected language request: ${method} ${path}`);
    })
  );
  const { user } = renderWithProviders(
    <AuthContext.Provider value={authenticatedSession('owner')}>
      <LanguageDraftProvider>
        <LanguageWorkspace lng="en" />
      </LanguageDraftProvider>
    </AuthContext.Provider>
  );
  const reply = await screen.findByRole('textbox', { name: 'languageQuarter.session.reply' });
  await user.type(reply, 'Vorrei un caffè');
  unavailable = true;
  await act(async () => {
    window.dispatchEvent(new Event('online'));
  });
  await screen.findByText('languageQuarter.errors.read');
  expect(reply).toHaveValue('Vorrei un caffè');
  const beforeRetry = calls.length;
  unavailable = false;
  await user.click(screen.getByRole('button', { name: 'languageQuarter.errors.retry' }));
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  expect(reply).toHaveValue('Vorrei un caffè');
  expect(calls.slice(beforeRetry)).toEqual(['GET /api/v1/training/attempts/' + current.id]);
  expect(calls.every(call => call.startsWith('GET '))).toBe(true);
  expect(screen.getByRole('heading', { name: 'languageQuarter.title' })).toHaveFocus();
});

it('says once, on the first partner line its model wrote without the beginning, that turns were left out', async () => {
  const turn = (sequence: number, omitted?: number): TrainingEvidence => ({
    id: `piece-${sequence}`,
    sequence,
    speaker: sequence % 2 ? 'person' : 'actor',
    provenance: sequence % 2 ? 'typed' : 'generated',
    text: `Battuta numero ${sequence}`,
    created_at: '2026-11-25T10:00:00Z',
    ...(omitted ? { omitted_turns: omitted } : {}),
  });
  const current = languageAttempt({
    phase: 'practising',
    card: COFFEE_CARD,
    evidence: [turn(1), turn(2), turn(3), turn(4, 1), turn(5), turn(6, 3)],
  });
  const state = { ...theatreWorkspace(current), active_attempts: { it: current.id } };
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof globalThis.fetch>().mockImplementation(async (input, init) => {
      const path = new URL(String(input), 'http://test.local').pathname;
      if ((init?.method ?? 'GET') === 'GET') {
        if (path.endsWith('/language/catalog')) return Response.json(LANGUAGE_CATALOG);
        if (path.endsWith('/language/learners'))
          return Response.json({ learners: [learner()], goals_chars: 600 });
        if (path.endsWith('/language/quarter')) return Response.json(ITALIAN_QUARTER);
        if (path.endsWith('/language/review-queue')) return Response.json(reviewQueue());
        if (path.endsWith('/training/language')) return Response.json(state);
        if (path.endsWith('/training/attempts/' + current.id)) return Response.json(current);
      }
      throw new Error(`Unexpected language request: ${path}`);
    })
  );
  renderWithProviders(
    <AuthContext.Provider value={authenticatedSession('owner')}>
      <LanguageDraftProvider>
        <LanguageWorkspace lng="en" />
      </LanguageDraftProvider>
    </AuthContext.Provider>
  );
  const first = (await screen.findByText('Battuta numero 4')).closest('li');
  if (!first) throw new Error('the windowed partner line is a list item');
  expect(within(first).getByText('theatre.window.reply')).toBeInTheDocument();
  expect(screen.getAllByText('theatre.window.reply')).toHaveLength(1);
});
