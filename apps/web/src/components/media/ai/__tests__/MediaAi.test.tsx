/**
 * The Media section's AI on the page, through the real mutation layer (only the HTTP client
 * is replaced): tonight's card, a search in plain words, « why watch it », a translation —
 * what each asks, what it shows, its cost or that it was kept, a refusal in the page's words,
 * and where the keyboard goes when an answer takes the place of the button that asked for it.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { webcrypto } from 'node:crypto';
import { generateUUID } from '@/lib/utils';
import type { RequestConfig } from '@/lib/api-client';
import type { MediaAIReceipt, MediaOperation } from '@/types/media-ai';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type {
  SearchResponse,
  TonightResponse,
  TranslationResponse,
  WhyResponse,
} from '@/types/media';
import { broadcast, channel, film } from '../../__tests__/fixtures';

const { post, receipts, account, stub } = vi.hoisted(() => ({
  post: vi.fn(),
  receipts: new Map<string, MediaAIReceipt>(),
  account: { id: '', timezone: 'Europe/Paris', language: 'fr' },
  stub: {
    t: (key: string, options?: Record<string, unknown>) =>
      options && Object.keys(options).length > 0 ? `${key}${JSON.stringify(options)}` : key,
    i18n: { language: 'fr', changeLanguage: () => undefined, getResourceBundle: () => ({}) },
  },
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return {
    ...original,
    default: {
      ...original.default,
      get: async (path: string) => {
        if (path === '/media/ai/metadata')
          return {
            timeout_seconds: { tonight: 180, search: 180, why: 240, translate: 600 },
            poll_budget_seconds: 60,
          };
        const found = receipts.get(path.split('/').at(-1) ?? '');
        if (!found) throw new original.ApiError('Not found', 404);
        return { ...found, replayed: true };
      },
      post: async (path: string, input: { request_id: string }, config?: RequestConfig) => {
        const result: TonightResponse | SearchResponse | WhyResponse | TranslationResponse =
          await post(path, input, config);
        const operation = path.split('/').at(-1) as MediaOperation;
        const receipt: MediaAIReceipt = {
          request_id: input.request_id,
          operation,
          state: 'succeeded',
          deadline: '2026-12-01T10:00:00Z',
          result_available: true,
          result,
          original_usage: result.usage,
          cost_known: true,
          response_origin: result.held ? 'held' : 'generated',
          replayed: false,
          error_code: null,
        };
        receipts.set(input.request_id, receipt);
        return receipt;
      },
    },
  };
});
vi.mock('react-i18next', () => ({
  useTranslation: () => stub,
  Trans: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: account }) }));

import { PlainWordsSearch } from '../PlainWordsSearch';
import { TonightAsk, TonightCard, useTonightPicks } from '../TonightCard';

/**
 * Tonight's question and its answer as the page holds them: asked from a tab's AI corner,
 * shown above both tabs, one state for both.
 */
function Tonight(props: Omit<Parameters<typeof TonightCard>[0], 'picks'>) {
  const picks = useTonightPicks();
  return (
    <>
      <TonightAsk picks={picks} />
      <TonightCard picks={picks} {...props} />
    </>
  );
}
import { TranslatableText } from '../TranslatableText';
import { WhyWatch } from '../WhyWatch';

const USAGE = {
  tokens_in: 120,
  tokens_out: 40,
  tokens_cache: 0,
  cost_eur: 0.0012,
  model_name: 'm',
};

it('keeps a completed search readable when production is disabled, without offering another POST', async () => {
  post.mockResolvedValue(searched({ tv: EMPTY_TV }));
  const onAnswer = vi.fn();
  const first = renderWithProviders(<PlainWordsSearch tab="tv" onAnswer={onAnswer} />);
  await first.user.type(screen.getByRole('textbox', { name: 'media.ai.search.label' }), 'a film');
  await first.user.click(screen.getByRole('button', { name: 'media.ai.search.submit' }));
  expect(await screen.findByText('media.ai.search.nothing')).toBeInTheDocument();
  first.unmount();
  renderWithProviders(<PlainWordsSearch tab="tv" onAnswer={onAnswer} enabled={false} />);
  expect(await screen.findByText('media.ai.search.nothing')).toBeInTheDocument();
  expect(screen.queryByRole('textbox')).toBeNull();
  expect(screen.queryByRole('button', { name: 'media.ai.search.submit' })).toBeNull();
  expect(post).toHaveBeenCalledTimes(1);
});

function tonight(overrides: Partial<TonightResponse['answer']> = {}): TonightResponse {
  return {
    usage: USAGE,
    held: false,
    answer: {
      country: 'FR',
      zone: 'Europe/Paris',
      day: '2026-11-27',
      guide_state: 'ready',
      pool: 'favorites',
      broadcasts: [
        {
          broadcast: broadcast({ title: 'Le Polar', start_at: '2026-11-27T20:10:00Z' }),
          channel: channel({ name: 'Arte' }),
          reason: 'A tense heist, rated 7.8.',
        },
      ],
      cinema_state: 'used',
      film: { film: film({ title: 'Le Film', vote_average: 8.1 }), reason: 'A patient drama.' },
      ...overrides,
    },
  };
}

beforeEach(() => {
  vi.stubGlobal('crypto', webcrypto);
  sessionStorage.clear();
  receipts.clear();
  account.id = generateUUID();
  post.mockReset();
  account.timezone = 'Europe/Paris';
  account.language = 'fr';
});

describe('tonight for me', () => {
  it('asks once, shows each pick with its reason and the cost, and opens a pick', async () => {
    post.mockResolvedValue(tonight());
    const onOpenBroadcast = vi.fn();
    const onOpenFilm = vi.fn();
    const { user } = renderWithProviders(
      <Tonight onOpenBroadcast={onOpenBroadcast} onOpenFilm={onOpenFilm} />
    );

    await user.click(screen.getByRole('button', { name: 'media.ai.tonight.ask' }));

    expect(post).toHaveBeenCalledWith(
      '/media/ai/tonight',
      { request_id: expect.any(String) },
      { timeout: 180000 }
    );
    expect(await screen.findByText('A tense heist, rated 7.8.')).toBeInTheDocument();
    expect(screen.getByText('A patient drama.')).toBeInTheDocument();
    expect(screen.getByText('media.ai.tonight.from_favorites')).toBeInTheDocument();
    expect(screen.getByText(/media\.ai\.cost\.label/)).toBeInTheDocument();
    // The answer took the place of the button: the keyboard is on its first pick.
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Le Polar' }))
    );
    // The guide's clock is the reader's: nothing more is said of it.
    expect(screen.queryByText(/media\.tv\.zone/)).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Le Polar' }));
    expect(onOpenBroadcast).toHaveBeenCalledWith(
      expect.objectContaining({ reason: 'A tense heist, rated 7.8.' }),
      'Europe/Paris'
    );
    await user.click(screen.getByRole('button', { name: 'Le Film' }));
    expect(onOpenFilm).toHaveBeenCalledWith(expect.objectContaining({ title: 'Le Film' }));
  });

  it('says a kept answer cost nothing, and what it could not read apart from what had nothing', async () => {
    post.mockResolvedValue({
      ...tonight({
        guide_state: 'preparing',
        broadcasts: [],
        pool: null,
        cinema_state: 'unavailable',
        film: null,
      }),
      usage: null,
      held: true,
    });
    const { user } = renderWithProviders(
      <Tonight onOpenBroadcast={vi.fn()} onOpenFilm={vi.fn()} />
    );

    await user.click(screen.getByRole('button', { name: 'media.ai.tonight.ask' }));

    expect(await screen.findByText('media.ai.tonight.nothing')).toBeInTheDocument();
    expect(screen.getByText('media.ai.tonight.guide_preparing')).toBeInTheDocument();
    expect(screen.getByText('media.ai.tonight.cinema_unavailable')).toBeInTheDocument();
    expect(screen.getByText('media.ai.cost.held')).toBeInTheDocument();
  });

  it('says nothing of a cinema the instance does not serve', async () => {
    post.mockResolvedValue({
      ...tonight({ cinema_state: 'disabled', film: null }),
      usage: null,
      held: true,
    });
    const { user } = renderWithProviders(
      <Tonight onOpenBroadcast={vi.fn()} onOpenFilm={vi.fn()} />
    );

    await user.click(screen.getByRole('button', { name: 'media.ai.tonight.ask' }));

    expect(await screen.findByText('media.ai.cost.held')).toBeInTheDocument();
    expect(screen.queryByText('media.ai.tonight.cinema_unavailable')).toBeNull();
    expect(screen.queryByText('media.ai.tonight.cinema_empty')).toBeNull();
  });

  it('gives the keyboard back to its button when the picks are closed', async () => {
    post.mockResolvedValue(tonight());
    const { user } = renderWithProviders(
      <Tonight onOpenBroadcast={vi.fn()} onOpenFilm={vi.fn()} />
    );
    await user.click(screen.getByRole('button', { name: 'media.ai.tonight.ask' }));
    const close = await screen.findByRole('button', { name: 'media.ai.tonight.close' });

    close.focus();
    await user.keyboard('{Enter}');

    // The answer leaves with the keyboard: it is handed on, never dropped on the page.
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'media.ai.tonight.close' })).toBeNull()
    );
    const again = screen.getByRole('button', { name: 'media.ai.tonight.ask' });
    await waitFor(() => expect(document.activeElement).toBe(again));
  });

  it('tells a failure in the page s words and asks again on request', async () => {
    post
      .mockRejectedValueOnce(new ApiError('failed', 502, { detail: { code: 'media_ai_failed' } }))
      .mockResolvedValueOnce(tonight());
    const { user } = renderWithProviders(
      <Tonight onOpenBroadcast={vi.fn()} onOpenFilm={vi.fn()} />
    );

    await user.click(screen.getByRole('button', { name: 'media.ai.tonight.ask' }));
    expect(await screen.findByText('media.ai.errors.media_ai_failed')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'media.ai.retry' }));

    expect(await screen.findByText('A tense heist, rated 7.8.')).toBeInTheDocument();
    expect(post).toHaveBeenCalledTimes(2);
  });

  it('offers no retry where a click cannot get past the refusal', async () => {
    post.mockRejectedValue(new ApiError('quota', 429, { detail: { code: 'media_ai_quota' } }));
    const { user } = renderWithProviders(
      <Tonight onOpenBroadcast={vi.fn()} onOpenFilm={vi.fn()} />
    );

    await user.click(screen.getByRole('button', { name: 'media.ai.tonight.ask' }));

    expect(await screen.findByText('media.ai.errors.media_ai_quota')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'media.ai.retry' })).toBeNull();
  });
});

const EMPTY_TV = {
  view: null,
  day: null,
  genres: [],
  slices: [],
  channels: [],
  search: null,
} satisfies NonNullable<SearchResponse['answer']['tv']>;

function searched(answer: Partial<SearchResponse['answer']>): SearchResponse {
  return {
    usage: USAGE,
    held: false,
    answer: { tab: 'tv', tv: null, cinema: null, unmatched: 0, ...answer },
  };
}

describe('a search in plain words', () => {
  it('sends the words and the tab, hands the filters over, and says what it did', async () => {
    const tv = {
      view: 'prime' as const,
      day: null,
      genres: ['movie' as const],
      slices: [],
      channels: [{ source_id: 'arte.fr', name: 'Arte' }],
      search: null,
    };
    post.mockResolvedValue(searched({ tv, unmatched: 2 }));
    const onAnswer = vi.fn();
    const { user } = renderWithProviders(<PlainWordsSearch tab="tv" onAnswer={onAnswer} />);

    await user.type(
      screen.getByRole('textbox', { name: 'media.ai.search.label' }),
      '  un film ce soir sur Arte '
    );
    await user.click(screen.getByRole('button', { name: 'media.ai.search.submit' }));

    expect(post).toHaveBeenCalledWith(
      '/media/ai/search',
      { text: 'un film ce soir sur Arte', tab: 'tv', request_id: expect.any(String) },
      { timeout: 180000 }
    );
    await waitFor(() =>
      expect(onAnswer).toHaveBeenCalledWith(
        expect.objectContaining({ tv }),
        post.mock.calls[0][1].request_id
      )
    );
    const status = screen.getByRole('status');
    expect(status).toHaveTextContent('media.ai.search.applied');
    expect(status).toHaveTextContent('media.ai.search.unmatched{"count":2}');
    // What it cost is said under it.
    expect(status).toHaveTextContent(/media\.ai\.cost\.label/);
  });

  it('says only the last search: a refusal never sits under the previous success', async () => {
    post
      .mockResolvedValueOnce(searched({ tv: { ...EMPTY_TV, view: 'prime' } }))
      .mockRejectedValueOnce(new ApiError('quota', 429, { detail: { code: 'media_ai_quota' } }));
    const { user } = renderWithProviders(<PlainWordsSearch tab="tv" onAnswer={vi.fn()} />);
    const field = screen.getByRole('textbox', { name: 'media.ai.search.label' });

    await user.type(field, 'ce soir');
    await user.keyboard('{Enter}');
    expect(await screen.findByText('media.ai.search.applied')).toBeInTheDocument();
    await user.keyboard('{Enter}');

    expect(await screen.findByText('media.ai.errors.media_ai_quota')).toBeInTheDocument();
    expect(screen.queryByText('media.ai.search.applied')).toBeNull();
  });

  it.each([
    ['tv', searched({ tv: null, unmatched: 1 })],
    ['tv', searched({ tv: EMPTY_TV, unmatched: 1 })],
    [
      'cinema',
      searched({
        tab: 'cinema',
        cinema: { view: null, genres: [], origin: null },
        unmatched: 1,
      }),
    ],
  ] as const)(
    'says when the words named no filter at all, and changes none (%s)',
    async (tab, answer) => {
      post.mockResolvedValue(answer);
      const onAnswer = vi.fn();
      const { user } = renderWithProviders(<PlainWordsSearch tab={tab} onAnswer={onAnswer} />);

      await user.type(
        screen.getByRole('textbox', { name: 'media.ai.search.label' }),
        'quelque chose'
      );
      await user.keyboard('{Enter}');

      expect(await screen.findByText('media.ai.search.nothing')).toBeInTheDocument();
      // The person's filters stay as they were: nothing is handed to the panel.
      expect(onAnswer).not.toHaveBeenCalled();
    }
  );

  it('asks nothing for empty words', async () => {
    const { user } = renderWithProviders(<PlainWordsSearch tab="tv" onAnswer={vi.fn()} />);

    await user.type(screen.getByRole('textbox', { name: 'media.ai.search.label' }), '   ');
    await user.click(screen.getByRole('button', { name: 'media.ai.search.submit' }));

    expect(post).not.toHaveBeenCalled();
  });
});

function why(brief = 'Worth your evening.'): WhyResponse {
  return { usage: null, held: true, answer: { brief } };
}

describe('why watch it', () => {
  it('asks for its work, shows the brief in place of the button and takes the keyboard there', async () => {
    post.mockResolvedValue(why());
    const { user } = renderWithProviders(<WhyWatch work={{ film: 550 }} />);

    const ask = screen.getByRole('button', { name: 'media.ai.why.ask' });
    ask.focus();
    await user.keyboard('{Enter}');

    expect(post).toHaveBeenCalledWith(
      '/media/ai/why',
      { film: 550, request_id: expect.any(String) },
      { timeout: 240000 }
    );
    const brief = await screen.findByRole('region', { name: 'media.ai.why.title' });
    expect(brief).toHaveTextContent('Worth your evening.');
    expect(brief).toHaveTextContent('media.ai.cost.held');
    await waitFor(() => expect(document.activeElement).toBe(brief));
  });

  it('says what a brief written now cost', async () => {
    post.mockResolvedValue({ usage: USAGE, held: false, answer: { brief: 'Worth it.' } });
    const { user } = renderWithProviders(<WhyWatch work={{ film: 550 }} />);

    await user.click(screen.getByRole('button', { name: 'media.ai.why.ask' }));

    const brief = await screen.findByRole('region', { name: 'media.ai.why.title' });
    expect(brief).toHaveTextContent(/media\.ai\.cost\.label/);
    expect(brief).not.toHaveTextContent('media.ai.cost.held');
  });

  it('compiles the critics, the anecdotes and the makers beside their sources (owner, 2026-12-05)', async () => {
    post.mockResolvedValue({
      usage: null,
      held: true,
      answer: {
        brief: 'A satire that has lost none of its bite.',
        reception: [
          { text: 'The critics praise a cult film.', page: 1, quote: 'a gleeful darkness' },
        ],
        anecdotes: [{ text: 'A 138-day shoot.', page: 2, quote: 'The shoot lasted 138 days.' }],
        career: 'From music videos to a style of his own.',
        careers: [
          {
            tmdb_id: 7467,
            name: 'David Fincher',
            role: 'director',
            works: [
              {
                kind: 'movie',
                tmdb_id: 807,
                title: 'Se7en',
                year: 1995,
                rating: 8.37,
                votes: 21000,
                role: 'director',
              },
            ],
            works_total: 12,
          },
        ],
        tips: ['See it in its original version.'],
        sources: [
          {
            number: 1,
            site: 'The Critic',
            kind: 'critic',
            url: 'https://critic.example/review',
            title: 'A review',
            read: 'page',
          },
          {
            number: 2,
            site: 'The Reference',
            kind: 'reference',
            url: 'https://reference.example/film',
            title: 'The film',
            read: 'excerpt',
          },
        ],
        research: 'used',
      },
    });
    const { user } = renderWithProviders(<WhyWatch work={{ film: 550 }} />);

    await user.click(screen.getByRole('button', { name: 'media.ai.why.ask' }));

    const brief = await screen.findByRole('region', { name: 'media.ai.why.title' });
    const critics = within(brief).getByRole('region', { name: 'media.ai.why.reception' });
    expect(critics).toHaveTextContent('The critics praise a cult film.');
    // The site's own words, then the site, opening its page outside LIA.
    expect(within(critics).getByText('a gleeful darkness')).toBeInTheDocument();
    expect(within(critics).getByRole('link', { name: /The Critic/ })).toHaveAttribute(
      'href',
      'https://critic.example/review'
    );
    const anecdotes = within(brief).getByRole('region', { name: 'media.ai.why.anecdotes' });
    expect(within(anecdotes).getByRole('link', { name: /The Reference/ })).toBeInTheDocument();
    const makers = within(brief).getByRole('region', { name: 'media.ai.why.behind_the_camera' });
    expect(makers).toHaveTextContent('From music videos to a style of his own.');
    // TMDB's own pages: the director's, then each of their other works'.
    expect(
      within(makers).getByRole('link', { name: /media\.ai\.why\.other_works/ })
    ).toHaveAttribute('href', 'https://www.themoviedb.org/person/7467');
    expect(within(makers).getByRole('link', { name: /Se7en/ })).toHaveAttribute(
      'href',
      'https://www.themoviedb.org/movie/807'
    );
    // The exact total beyond the list.
    expect(makers).toHaveTextContent('media.ai.why.more_works');
    expect(within(brief).getByRole('region', { name: 'media.ai.why.tips' })).toHaveTextContent(
      'See it in its original version.'
    );
    // A research that was used says nothing of itself.
    expect(brief).not.toHaveTextContent('media.ai.why.research_');
  });

  it('never links an address a browser should not open, and still names the site', async () => {
    post.mockResolvedValue({
      usage: null,
      held: true,
      answer: {
        brief: 'Worth it.',
        reception: [
          { text: 'A critic praises it.', page: 1, quote: 'a gleeful darkness' },
          // The same page's same words twice: two points still, each drawn.
          { text: 'Another reading of it.', page: 1, quote: 'a gleeful darkness' },
        ],
        sources: [
          {
            number: 1,
            site: 'The Critic',
            kind: 'critic',
            url: 'javascript:alert(1)',
            title: 'A review',
            read: 'page',
          },
        ],
        research: 'used',
      },
    });
    const { user } = renderWithProviders(<WhyWatch work={{ film: 550 }} />);

    await user.click(screen.getByRole('button', { name: 'media.ai.why.ask' }));

    const brief = await screen.findByRole('region', { name: 'media.ai.why.title' });
    const critics = within(brief).getByRole('region', { name: 'media.ai.why.reception' });
    expect(within(critics).queryByRole('link')).toBeNull();
    expect(within(critics).getAllByText(/The Critic/)).toHaveLength(2);
    expect(within(critics).getAllByRole('listitem')).toHaveLength(2);
  });

  it('says when the specialised sites could not be read', async () => {
    post.mockResolvedValue({
      usage: null,
      held: true,
      answer: { brief: 'Worth it.', research: 'unavailable' },
    });
    const { user } = renderWithProviders(<WhyWatch work={{ film: 550 }} />);

    await user.click(screen.getByRole('button', { name: 'media.ai.why.ask' }));

    const brief = await screen.findByRole('region', { name: 'media.ai.why.title' });
    expect(brief).toHaveTextContent('media.ai.why.research_unavailable');
    expect(within(brief).queryByRole('region', { name: 'media.ai.why.reception' })).toBeNull();
  });

  it('names a broadcast by its channel and its start', async () => {
    post.mockResolvedValue(why());
    const { user } = renderWithProviders(
      <WhyWatch work={{ channel: 'arte.fr', start: '2026-11-27T20:10:00+00:00' }} />
    );

    await user.click(screen.getByRole('button', { name: 'media.ai.why.ask' }));

    expect(post).toHaveBeenCalledWith(
      '/media/ai/why',
      { channel: 'arte.fr', start: '2026-11-27T20:10:00+00:00', request_id: expect.any(String) },
      { timeout: 240000 }
    );
  });
});

function translated(text = 'Un synopsis en français.'): TranslationResponse {
  return { usage: USAGE, held: false, answer: { text, source_language: 'en' } };
}

describe('a translation', () => {
  it('is offered only for a text in another language than the reader s, with the AI on', () => {
    const { rerender } = renderWithProviders(
      <TranslatableText text="Le texte." language="fr" work={{ film: 1 }} ai />
    );
    expect(screen.queryByRole('button')).toBeNull();

    rerender(<TranslatableText text="The text." language="en" work={{ film: 1 }} ai={false} />);
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.getByText('The text.')).toBeInTheDocument();

    rerender(<TranslatableText text="The text." language={null} work={{ film: 1 }} ai />);
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('shows the translation, says it is one, and switches with the original on ONE button', async () => {
    post.mockResolvedValue(translated());
    const { user } = renderWithProviders(
      <TranslatableText
        text="An English synopsis."
        language="en"
        work={{ film: 550 }}
        ai
        originalNote="the synopsis is in English"
      />
    );
    expect(screen.getByText('the synopsis is in English')).toBeInTheDocument();
    const button = screen.getByRole('button', { name: /media\.ai\.translate\.ask/ });

    button.focus();
    await user.keyboard('{Enter}');

    expect(post).toHaveBeenCalledWith(
      '/media/ai/translate',
      { film: 550, request_id: expect.any(String) },
      { timeout: 600000 }
    );
    expect(await screen.findByText('Un synopsis en français.')).toBeInTheDocument();
    expect(screen.getByText(/media\.ai\.translate\.from/)).toBeInTheDocument();
    expect(screen.queryByText('the synopsis is in English')).toBeNull();
    // The same button, renamed: the keyboard did not move.
    expect(document.activeElement).toBe(button);
    expect(button).toHaveAccessibleName('media.ai.translate.show_original');

    // A translation written now says what it cost.
    expect(screen.getByText(/media\.ai\.cost\.label/)).toBeInTheDocument();

    await user.keyboard('{Enter}');
    expect(screen.getByText('An English synopsis.')).toBeInTheDocument();
    expect(button).toHaveAccessibleName('media.ai.translate.show_translation');
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('is offered for the account s language, which the server translates into', () => {
    // A French page for a German account: a French synopsis is foreign to its reader.
    account.language = 'de';
    renderWithProviders(<TranslatableText text="Le texte." language="fr" work={{ film: 1 }} ai />);

    expect(screen.getByRole('button', { name: /media\.ai\.translate\.ask/ })).toHaveAccessibleName(
      /allemand|Deutsch|German/
    );
  });
});

describe('tonight s clock', () => {
  it('names the guide s clock when it is not the reader s', async () => {
    account.timezone = 'America/Montreal';
    post.mockResolvedValue(tonight());
    const { user } = renderWithProviders(
      <Tonight onOpenBroadcast={vi.fn()} onOpenFilm={vi.fn()} />
    );

    await user.click(screen.getByRole('button', { name: 'media.ai.tonight.ask' }));

    expect(await screen.findByText(/media\.tv\.zone/)).toBeInTheDocument();
  });
});
