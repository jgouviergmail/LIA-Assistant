import { webcrypto } from 'node:crypto';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders } from '@/__tests__/test-utils';
import { NewsArticleAssist } from '../NewsArticleAssist';
import { article } from './fixtures';
import type { NewsAssistHistory, NewsAssistView, NewsJob } from '@/types/news';

const account = vi.hoisted(() => ({ id: '36a7804c-265d-4920-bb93-fde1a9e36b99' }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: account }) }));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
beforeEach(() => {
  account.id = '36a7804c-265d-4920-bb93-fde1a9e36b99';
  vi.stubGlobal('crypto', webcrypto);
  sessionStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

const POINT = "L'étude présente des résultats préliminaires.";
const PASSAGE = 'Les résultats restent préliminaires.';

const job: NewsJob = {
  job_id: 'fc144d0f-38a3-4f90-99b7-b94b8f5b1d75',
  replaces_job_id: null,
  state: 'succeeded',
  call_ids: ['call'],
  reserved_eur: '0',
  usage: {
    reported_eur: '0.002',
    billed_eur: '0.002',
    input_tokens: 100,
    output_tokens: 30,
    cache_read_tokens: 0,
    cache_write_tokens: 0,
    final: true,
  },
};
const result: NewsAssistView = {
  job,
  action: 'summarize',
  language: 'fr',
  stale: false,
  covered_articles: 1,
  total_articles: 1,
  created_at: '2026-12-01T10:00:00Z',
  sources: [
    {
      id: 1,
      ref: article.ref,
      title: 'Une découverte',
      source_label: 'Public Science',
      published_at: null,
      scope: 'excerpt',
      blocks: [{ id: 'body', kind: 'paragraph', text: PASSAGE }],
    },
  ],
  answer: {
    language: 'fr',
    absent: false,
    groups: [],
    matches: [],
    points: [
      { kind: 'reported', text: POINT, quotes: [{ article: 1, block: 'body', quote: PASSAGE }] },
    ],
  },
};
const NO_HISTORY: NewsAssistHistory = { items: [], total: 0 };

function wire(value: NewsAssistView = result, history: NewsAssistHistory = NO_HISTORY) {
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (url, options) => {
    const path = String(url);
    if (path.endsWith('/assists/history')) return Response.json(history);
    if (path.endsWith('/assists')) return Response.json(value, { status: 202 });
    if (path.includes('/assists/')) return Response.json(value);
    if (path.includes('/jobs/')) return Response.json(job);
    throw new Error(`Unexpected request ${path} ${options?.method}`);
  });
  vi.stubGlobal('fetch', fetch);
  return fetch;
}
const acts = (fetch: ReturnType<typeof wire>) =>
  fetch.mock.calls.filter(([url]) => String(url).endsWith('/assists'));
const actBody = (fetch: ReturnType<typeof wire>, index: number) =>
  JSON.parse(String(acts(fetch)[index]?.[1]?.body));

function mount(own: Partial<Parameters<typeof NewsArticleAssist>[0]> = {}) {
  return renderWithProviders(
    <NewsArticleAssist
      reference={article.ref}
      lng="fr"
      ready
      allowed
      questionLimit={1600}
      {...own}
    />
  );
}
const chip = (action: 'summarize' | 'explain' | 'question') =>
  screen.getByRole('button', { name: `news.ai.actions.${action}` });

describe('LIA beside an article', () => {
  it('offers its acts by name and asks a model only on a press', async () => {
    const fetch = wire();
    const user = userEvent.setup();
    mount();
    const offered = within(screen.getByRole('group', { name: 'news.ai.article_title' }))
      .getAllByRole('button')
      .map(button => button.textContent);
    expect(offered).toEqual([
      'news.ai.actions.summarize',
      'news.ai.actions.explain',
      'news.ai.actions.fact_check',
      'news.ai.actions.question',
    ]);
    // Opening the panel reads what was already asked, and asks nothing.
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(fetch.mock.calls.every(([url]) => String(url).endsWith('/assists/history'))).toBe(true);
    await user.click(chip('summarize'));
    expect(await screen.findByText(POINT)).toBeVisible();
    expect(acts(fetch)).toHaveLength(1);
    expect(actBody(fetch, 0)).toMatchObject({
      action: 'summarize',
      refs: [article.ref],
      scope: 'body',
    });
  });

  it('keeps the quoted passages one press away, and says what the answer cost', async () => {
    wire();
    const user = userEvent.setup();
    mount();
    await user.click(chip('explain'));
    await screen.findByText(POINT);
    expect(screen.queryByText(PASSAGE)).not.toBeInTheDocument();
    const passages = screen.getByRole('button', { name: 'news.ai.passages_show' });
    expect(passages).toHaveAttribute('aria-expanded', 'false');
    await user.click(passages);
    expect(screen.getByText(PASSAGE)).toBeVisible();
    expect(screen.getByRole('button', { name: 'news.ai.passages_hide' })).toHaveAttribute(
      'aria-expanded',
      'true'
    );
    // One article: its points name no source chip, the article is the one being read.
    expect(screen.queryByRole('list', { name: 'news.ai.sources' })).not.toBeInTheDocument();
    expect(screen.getByText('news.ai.facts.from')).toBeVisible();
    expect(screen.getByText(/0,002/)).toBeVisible();
  });

  it('says so when the article does not hold the answer', async () => {
    wire({
      ...result,
      action: 'question',
      answer: { ...result.answer!, absent: true, points: [] },
    });
    const user = userEvent.setup();
    mount();
    await user.click(chip('question'));
    await user.type(screen.getByRole('textbox', { name: 'news.ai.question_label' }), 'Pourquoi ?');
    await user.click(screen.getByRole('button', { name: 'news.ai.question_send' }));
    expect(await screen.findByText('news.ai.absent')).toBeVisible();
    // The question asked stays written above its answer.
    expect(screen.getByText('Pourquoi ?')).toBeVisible();
  });

  it('only retries a financially closed failure on a new explicit click', async () => {
    const fetch = wire({ ...result, answer: null, job: { ...job, state: 'failed' } });
    const user = userEvent.setup();
    mount();
    await user.click(chip('summarize'));
    const retry = await screen.findByRole('button', { name: 'news.jobs.retry' });
    expect(screen.getByText('news.ai.states.failed')).toBeVisible();
    expect(acts(fetch)).toHaveLength(1);
    await user.click(retry);
    await waitFor(() => expect(acts(fetch)).toHaveLength(2));
    expect(actBody(fetch, 1)).toMatchObject({ retry_job_id: job.job_id, action: 'summarize' });
    expect(actBody(fetch, 1).command_id).not.toBe(actBody(fetch, 0).command_id);
  });

  it('never retries unknown provider work on its own, and replaces it only once told the cost', async () => {
    const fetch = wire({
      ...result,
      answer: null,
      stale: true,
      sources: [],
      job: { ...job, state: 'uncertain', usage: { ...job.usage, final: false } },
    });
    const user = userEvent.setup();
    mount();
    await user.click(chip('summarize'));
    expect(await screen.findByText('news.ai.states.uncertain')).toBeVisible();
    expect(screen.queryByText(POINT)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'news.jobs.retry' })).not.toBeInTheDocument();
    // Reading its state again asks nothing of a model.
    await user.click(screen.getByRole('button', { name: 'news.jobs.check' }));
    expect(acts(fetch)).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: 'news.jobs.new_request' }));
    expect(acts(fetch)).toHaveLength(1);
    await user.click(await screen.findByRole('button', { name: 'news.jobs.new_confirm' }));
    await waitFor(() => expect(acts(fetch)).toHaveLength(2));
    expect(actBody(fetch, 1)).toMatchObject({
      replacement: { job_id: job.job_id, acknowledge_extra_cost: true },
    });
  });

  it('withholds a written answer whose article changed, and offers no second paid act for it', async () => {
    wire({ ...result, answer: null, stale: true, sources: [] });
    const user = userEvent.setup();
    mount();
    await user.click(chip('summarize'));
    expect(await screen.findByText('news.ai.states.stale')).toBeVisible();
    expect(screen.queryByText(POINT)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'news.jobs.retry' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'news.jobs.new_request' })).not.toBeInTheDocument();
  });

  it('aborts an old owner request and cannot publish its late answer to the new account', async () => {
    const pending = Promise.withResolvers<Response>();
    const fetch = wire();
    fetch.mockImplementation(async url =>
      String(url).endsWith('/assists') ? pending.promise : Response.json(NO_HISTORY)
    );
    const user = userEvent.setup();
    const { rerender } = mount();
    await user.click(chip('summarize'));
    await waitFor(() => expect(acts(fetch)).toHaveLength(1));
    const sent = acts(fetch)[0];
    account.id = 'dc76dab2-03f1-4897-87c8-c8179213404e';
    rerender(
      <NewsArticleAssist reference={article.ref} lng="fr" ready allowed questionLimit={1600} />
    );
    await waitFor(() => expect(sent?.[1]?.signal?.aborted).toBe(true));
    pending.resolve(Response.json(result));
    await waitFor(() => expect(screen.queryByText(POINT)).not.toBeInTheDocument());
    expect(fetch.mock.calls.some(([url]) => String(url).includes(job.job_id))).toBe(false);
  });

  it('keeps question words out of URLs and session storage and keeps a retry identity', async () => {
    const fetch = wire({ ...result, action: 'question' });
    const user = userEvent.setup();
    mount();
    const toggle = chip('question');
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    await user.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    const field = screen.getByRole('textbox', { name: 'news.ai.question_label' });
    // An empty question is refused in place, and asks nothing.
    await user.click(screen.getByRole('button', { name: 'news.ai.question_send' }));
    expect(acts(fetch)).toHaveLength(0);
    await user.type(field, 'Question privée sur le littoral');
    await user.click(screen.getByRole('button', { name: 'news.ai.question_send' }));
    await waitFor(() => expect(acts(fetch)).toHaveLength(1));
    expect(fetch.mock.calls.every(([url]) => !String(url).includes('Question'))).toBe(true);
    expect(JSON.stringify(sessionStorage)).not.toContain('Question privée');
    expect(actBody(fetch, 0)).toMatchObject({
      action: 'question',
      question: 'Question privée sur le littoral',
    });
    // Once asked, the field closes: the same words asked again are the same act.
    await waitFor(() => expect(screen.queryByRole('textbox')).not.toBeInTheDocument());
    await user.click(chip('question'));
    await user.type(
      screen.getByRole('textbox', { name: 'news.ai.question_label' }),
      'Question privée sur le littoral'
    );
    await user.click(screen.getByRole('button', { name: 'news.ai.question_send' }));
    await waitFor(() => expect(acts(fetch)).toHaveLength(2));
    expect(acts(fetch)[1]?.[1]?.body).toBe(acts(fetch)[0]?.[1]?.body);
  });

  it('lists what was already asked, and reads an earlier answer again without a new act', async () => {
    const fetch = wire(result, {
      total: 2,
      items: [
        {
          job_id: job.job_id,
          action: 'summarize',
          question: null,
          scope: 'body',
          state: 'succeeded',
          created_at: '2026-12-01T10:00:00Z',
        },
        {
          job_id: 'a3b0c5a4-7c0f-4c6c-9d6d-0b6b7d0d5f11',
          action: 'question',
          question: 'Qui a financé l’étude ?',
          scope: 'body',
          state: 'succeeded',
          created_at: '2026-12-01T09:00:00Z',
        },
      ],
    });
    const user = userEvent.setup();
    mount();
    expect(await screen.findByText('news.ai.history')).toBeVisible();
    // An earlier question is listed by its words, another act by its name.
    const earlier = screen.getByRole('button', { name: /^news\.ai\.actions\.summarize\s*·/ });
    expect(screen.getByRole('button', { name: /^Qui a financé l’étude \?\s*·/ })).toBeVisible();
    await user.click(earlier);
    expect(await screen.findByText(POINT)).toBeVisible();
    expect(earlier).toHaveAttribute('aria-pressed', 'true');
    expect(acts(fetch)).toHaveLength(0);
    expect(fetch.mock.calls.some(([url]) => String(url).endsWith(`/assists/${job.job_id}`))).toBe(
      true
    );
  });

  it('waits and says why until the article is shown in the reader’s language', async () => {
    const fetch = wire();
    const user = userEvent.setup();
    mount({ ready: false });
    expect(screen.getByText('news.ai.prepare_first')).toBeVisible();
    // What the acts do is said only where they can be asked.
    expect(screen.queryByText('news.ai.article_hint')).not.toBeInTheDocument();
    for (const action of ['summarize', 'explain', 'question'] as const) {
      expect(chip(action)).toHaveAttribute('aria-disabled', 'true');
      await user.click(chip(action));
    }
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(fetch.mock.calls.every(([url]) => String(url).endsWith('/assists/history'))).toBe(true);
  });

  it('says before a press what the first two acts do: an explanation searches the web', () => {
    wire(result);
    mount();
    expect(screen.getByText('news.ai.article_hint')).toBeVisible();
    expect(screen.queryByText('news.ai.prepare_first')).not.toBeInTheDocument();
  });

  it('withdraws new acts when the instance closed them, and keeps earlier answers readable', async () => {
    const fetch = wire(result, {
      total: 1,
      items: [
        {
          job_id: job.job_id,
          action: 'explain',
          question: null,
          scope: 'body',
          state: 'succeeded',
          created_at: '2026-12-01T10:00:00Z',
        },
      ],
    });
    const user = userEvent.setup();
    mount({ allowed: false });
    expect(screen.getByText('news.ai.disabled')).toBeVisible();
    expect(screen.queryByText('news.ai.article_hint')).not.toBeInTheDocument();
    await user.click(chip('summarize'));
    expect(acts(fetch)).toHaveLength(0);
    await user.click(
      await screen.findByRole('button', { name: /^news\.ai\.actions\.explain\s*·/ })
    );
    expect(await screen.findByText(POINT)).toBeVisible();
    expect(acts(fetch)).toHaveLength(0);
  });
});
