/** Each kind of answer is read in the shape of what it is, and says where its words come from. */
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type {
  NewsAIPoint,
  NewsAssistView,
  NewsEvidenceArticle,
  NewsWebContext,
  NewsWebSource,
} from '@/types/news';
import { NewsAssistAnswer } from '../NewsAssistAnswer';

vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { timezone: 'Europe/Paris' } }) }));

const article = (id: number): NewsEvidenceArticle => ({
  id,
  ref: { article_id: `article-${id}`, revision_id: `revision-${id}` },
  title: `Titre ${id}`,
  source_label: `Source ${id}`,
  published_at: null,
  scope: 'full',
  blocks: [],
  has_image: true,
});
const page = (id: number, own: Partial<NewsWebSource> = {}): NewsWebSource => ({
  id,
  url: `https://site${id}.example/analyse`,
  site: `site${id}.example`,
  title: `Analyse ${id}`,
  blocks: [],
  ...own,
});
const web = (own: Partial<NewsWebContext> = {}): NewsWebContext => ({
  status: 'used',
  provider: 'searxng',
  query: 'Titre 1',
  searched_at: '2026-12-01T10:00:00Z',
  sources: [page(2), page(3)],
  ...own,
});
const point = (kind: NewsAIPoint['kind'], text: string, ...from: number[]): NewsAIPoint => ({
  kind,
  text,
  quotes: from.map(source => ({ article: source, block: 'b', quote: `Passage ${source}` })),
});

function view(
  action: NewsAssistView['action'],
  points: NewsAIPoint[],
  own: Partial<NewsAssistView> = {}
): NewsAssistView {
  return {
    job: {
      job_id: 'job',
      replaces_job_id: null,
      state: 'succeeded',
      call_ids: ['call'],
      reserved_eur: '0',
      usage: {
        reported_eur: '0.004',
        billed_eur: '0.004',
        input_tokens: 1200,
        output_tokens: 200,
        cache_read_tokens: 0,
        cache_write_tokens: 0,
        final: true,
      },
    },
    action,
    language: 'fr',
    stale: false,
    covered_articles: 1,
    total_articles: 1,
    created_at: '2026-12-01T06:05:00Z',
    sources: [article(1)],
    answer: { language: 'fr', absent: false, points, groups: [], matches: [] },
    ...own,
  };
}

const EXPLANATION = [
  point('reported', 'Le comité laisse son taux inchangé.', 1),
  point('explanation', 'Le crédit ne coûtera pas plus cher.', 1),
  point('context', 'Selon site2.example, la prévision avait déjà été réduite.', 2),
  point('outlook', 'Une baisse pourrait suivre au printemps.', 1),
];
const mount = (value: NewsAssistView) =>
  renderWithProviders(<NewsAssistAnswer value={value} lng="fr" />);

describe('« in brief »', () => {
  it('lists the article’s facts in order, and names no source under its one article', () => {
    mount(
      view('summarize', [
        point('reported', 'Le taux reste à 2 %.', 1),
        point('reported', 'La croissance prévue passe à 1,1 %.', 1),
      ])
    );
    expect(screen.getAllByRole('listitem').map(item => item.textContent)).toEqual([
      'Le taux reste à 2 %.',
      'La croissance prévue passe à 1,1 %.',
    ]);
    expect(screen.queryByRole('heading')).not.toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });
});

describe('« explain »', () => {
  it('reads in three parts: the subject’s context, what the article says, where it may lead', () => {
    mount(view('explain', EXPLANATION, { web: web() }));
    expect(screen.getAllByRole('heading', { level: 4 }).map(part => part.textContent)).toEqual([
      'news.ai.parts.context',
      'news.ai.parts.article',
      'news.ai.parts.outlook',
    ]);
    // What the article says and what it means stand together, in the order written.
    const said = screen.getByText('Le comité laisse son taux inchangé.').closest('section');
    expect(within(said!).getByText('Le crédit ne coûtera pas plus cher.')).toBeVisible();
  });

  it('names the page a point of context comes from, opened outside LIA in a new tab', () => {
    mount(view('explain', EXPLANATION, { web: web() }));
    const pages = screen.getByRole('list', { name: 'news.ai.web.pages' });
    // The page quoted, and only it: the other page the search read is not a source.
    const [link, ...others] = within(pages).getAllByRole('link');
    expect(others).toHaveLength(0);
    expect(link).toHaveAttribute('href', 'https://site2.example/analyse');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    expect(link).toHaveAccessibleName(/site2\.example.*Analyse 2.*news\.ai\.web\.new_tab/);
    // The search is said: pages another publisher wrote, which LIA did not verify.
    expect(screen.getByText('news.ai.web.used')).toBeVisible();
  });

  it('never links an address a browser should not open, and still names the page', () => {
    const hostile = web({ sources: [page(2, { url: 'javascript:alert(1)' })] });
    mount(view('explain', EXPLANATION, { web: hostile }));
    const pages = screen.getByRole('list', { name: 'news.ai.web.pages' });
    expect(within(pages).queryByRole('link')).not.toBeInTheDocument();
    expect(within(pages).getByText('site2.example')).toBeVisible();
    expect(within(pages).getByText('Analyse 2')).toBeVisible();
  });

  it.each([
    ['found nothing', web({ status: 'empty', sources: [] }), 'news.ai.web.empty'],
    ['did not answer', web({ status: 'unavailable', sources: [] }), 'news.ai.web.unavailable'],
    [
      'is not offered',
      web({ status: 'disabled', provider: null, query: null, searched_at: null, sources: [] }),
      'news.ai.web.disabled',
    ],
    // Pages were read and none bore on the article: not « nothing found ».
    ['read pages it did not use', web(), 'news.ai.web.unquoted'],
    // Pages were found and could not be read beside a long article: a cut that is said.
    [
      'found pages that did not fit',
      web({ status: 'omitted', sources: [] }),
      'news.ai.web.omitted',
    ],
  ])('says so when the search %s, and writes no context', (_reason, context, sentence) => {
    const points = EXPLANATION.filter(entry => entry.kind !== 'context');
    mount(view('explain', points, { web: context }));
    expect(screen.getByText(sentence)).toBeVisible();
    expect(screen.queryByText('news.ai.parts.context')).not.toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'news.ai.web.pages' })).not.toBeInTheDocument();
  });

  it('says nothing of a search for an explanation written without one', () => {
    mount(view('explain', EXPLANATION.slice(0, 2)));
    expect(screen.queryByText(/news\.ai\.web\./)).not.toBeInTheDocument();
  });

  it('attributes each passage to who wrote it: the article’s publisher, or the page’s site', async () => {
    const { user } = mount(view('explain', EXPLANATION, { web: web() }));
    await user.click(screen.getByRole('button', { name: 'news.ai.passages_show' }));
    const origins = [...document.querySelectorAll('q')].map(passage => [
      passage.textContent,
      passage.parentElement?.querySelector('span')?.textContent,
    ]);
    expect(origins).toEqual([
      ['Passage 2', 'site2.example'],
      ['Passage 1', 'Source 1'],
      ['Passage 1', 'Source 1'],
      ['Passage 1', 'Source 1'],
    ]);
  });

  it('sets what the model adds of its own apart from what is quoted, and says whose it is', () => {
    const value = view('explain', EXPLANATION, { web: web() });
    value.answer!.insights = [
      { kind: 'knowledge', text: 'Un taux directeur est le prix auquel la banque prête.' },
      { kind: 'scenario', text: 'Si la croissance ralentit, une baisse est possible.' },
      { kind: 'scenario', text: 'Sinon, le statu quo peut durer.' },
    ];
    mount(value);
    // What it knows stands with the context, under words saying it is the model's and dated.
    const context = screen
      .getByRole('heading', { name: 'news.ai.parts.context' })
      .closest('section');
    const known = within(context!).getByRole('group', { name: 'news.ai.insights.knowledge' });
    expect(within(known).getByText(/Un taux directeur/)).toBeVisible();
    expect(within(known).getByText('news.ai.insights.knowledge_note')).toBeVisible();
    // What it foresees stands with the outlook, each scenario its own line.
    const outlook = screen
      .getByRole('heading', { name: 'news.ai.parts.outlook' })
      .closest('section');
    const foreseen = within(outlook!).getByRole('group', { name: 'news.ai.insights.scenario' });
    expect(
      within(foreseen)
        .getAllByRole('listitem')
        .map(item => item.textContent)
    ).toEqual([
      'Si la croissance ralentit, une baisse est possible.',
      'Sinon, le statu quo peut durer.',
    ]);
    expect(within(foreseen).getByText('news.ai.insights.scenario_note')).toBeVisible();
    // The article's own part holds none of it, and none of it names a source.
    const said = screen.getByRole('heading', { name: 'news.ai.parts.article' }).closest('section');
    expect(within(said!).queryByRole('group')).not.toBeInTheDocument();
    expect(within(known).queryByRole('link')).not.toBeInTheDocument();
  });

  it('keeps a part the model alone wrote, and says the search quoted no page', () => {
    const points = EXPLANATION.filter(entry => entry.kind !== 'context');
    const value = view('explain', points, { web: web() });
    value.answer!.insights = [{ kind: 'knowledge', text: 'Un taux directeur est un prix.' }];
    mount(value);
    expect(screen.getByRole('heading', { name: 'news.ai.parts.context' })).toBeVisible();
    // Pages were read and none was quoted: the model's own words are no page.
    expect(screen.getByText('news.ai.web.unquoted')).toBeVisible();
  });

  it('reads an explanation written before the model could add anything', () => {
    mount(view('explain', EXPLANATION, { web: web() }));
    expect(screen.queryByRole('group')).not.toBeInTheDocument();
  });

  it('reads a context naming no dimension as it did, under no « other angles »', () => {
    // An answer written before 2026-12-05: « other » is other than a dimension it never named.
    mount(view('explain', EXPLANATION, { web: web() }));
    const context = screen
      .getByRole('heading', { name: 'news.ai.parts.context' })
      .closest('section');
    expect(within(context!).queryByRole('heading', { level: 5 })).not.toBeInTheDocument();
    expect(
      within(context!).getByText('Selon site2.example, la prévision avait déjà été réduite.')
    ).toBeVisible();
  });

  // The owner's method (2026-12-05): the context by dimension, the information said plainly
  // then decoded for the expert, the model's reading between the lines, a broadened outlook.
  it('tells the context by its dimensions, in their listed order, the unnamed last', () => {
    const points = [
      {
        ...point('context', 'Selon site2.example, le taux a doublé en un an.', 2),
        dimension: 'economic',
      },
      {
        ...point('context', 'Selon site2.example, la loi date de 1998.', 2),
        dimension: 'historical',
      },
      point('context', 'Selon site2.example, un autre éclairage.', 2),
      point('reported', 'Le comité laisse son taux inchangé.', 1),
    ];
    const value = view('explain', points, { web: web() });
    value.answer!.insights = [
      {
        kind: 'knowledge',
        text: 'Une banque centrale fixe le prix du crédit.',
        dimension: 'economic',
      },
    ];
    mount(value);
    const context = screen
      .getByRole('heading', { name: 'news.ai.parts.context' })
      .closest('section');
    expect(
      within(context!)
        .getAllByRole('heading', { level: 5 })
        .map(heading => heading.textContent)
    ).toEqual([
      'news.ai.dimensions.historical',
      'news.ai.dimensions.economic',
      'news.ai.dimensions.other',
    ]);
    // What the model knows stands under the dimension it tells.
    const economy = within(context!)
      .getByRole('heading', { name: 'news.ai.dimensions.economic' })
      .closest('div');
    expect(
      within(economy!).getByText('Selon site2.example, le taux a doublé en un an.')
    ).toBeVisible();
    expect(
      within(economy!).getByRole('group', { name: 'news.ai.insights.knowledge' })
    ).toHaveTextContent('Une banque centrale fixe le prix du crédit.');
  });

  it('says the information plainly first, then as the article states it, then decoded', () => {
    const points = [
      point('decoding', 'Le comité temporise avant les élections.', 1),
      point('reported', 'Le comité laisse son taux inchangé.', 1),
      point('explanation', 'Le crédit ne coûtera pas plus cher.', 1),
    ];
    const value = view('explain', points);
    value.answer!.insights = [
      { kind: 'between_lines', text: 'La prudence du comité dit son inquiétude.' },
    ];
    mount(value);
    const information = screen
      .getByRole('heading', { name: 'news.ai.parts.article' })
      .closest('section');
    expect(
      within(information!)
        .getAllByRole('heading', { level: 5 })
        .map(heading => heading.textContent)
    ).toEqual([
      'news.ai.explanation.plain',
      'news.ai.explanation.reported',
      'news.ai.explanation.decoding',
    ]);
    // The model's reading between the lines is its own, framed and said so, in this part.
    const reading = within(information!).getByRole('group', {
      name: 'news.ai.insights.between_lines',
    });
    expect(reading).toHaveTextContent('La prudence du comité dit son inquiétude.');
    expect(within(reading).getByText('news.ai.insights.between_lines_note')).toBeVisible();
  });

  it('broadens the outlook in its reading order, whatever order the model wrote it in', () => {
    const value = view('explain', [point('reported', 'Le comité laisse son taux inchangé.', 1)]);
    value.answer!.insights = [
      { kind: 'expert_view', text: 'La décision est prudente et justifiée.' },
      { kind: 'to_watch', text: 'La prochaine réunion, en mars.' },
      { kind: 'scenario', text: 'Si l’inflation reflue, une baisse suivra.' },
      { kind: 'impact', text: 'Les prêts immobiliers restent chers.' },
    ];
    mount(value);
    const outlook = screen
      .getByRole('heading', { name: 'news.ai.parts.outlook' })
      .closest('section');
    expect(
      within(outlook!)
        .getAllByRole('group')
        .map(group => group.getAttribute('aria-label'))
    ).toEqual([
      'news.ai.insights.impact',
      'news.ai.insights.scenario',
      'news.ai.insights.to_watch',
      'news.ai.insights.expert_view',
    ]);
  });
});

describe('the passages of an answer', () => {
  it('start folded again when another answer is drawn in its place', async () => {
    const first = view('summarize', [point('reported', 'Le taux reste à 2 %.', 1)]);
    const { user, rerender } = mount(first);
    await user.click(screen.getByRole('button', { name: 'news.ai.passages_show' }));
    expect(document.querySelector('q')).not.toBeNull();
    const second = view('explain', EXPLANATION.slice(0, 2));
    rerender(
      <NewsAssistAnswer value={{ ...second, job: { ...second.job, job_id: 'other' } }} lng="fr" />
    );
    expect(document.querySelector('q')).toBeNull();
    expect(screen.getByRole('button', { name: 'news.ai.passages_show' })).toHaveAttribute(
      'aria-expanded',
      'false'
    );
  });
});

describe('the passages of a single article', () => {
  it('name no source: every passage is the article’s', async () => {
    const { user } = mount(view('summarize', [point('reported', 'Le taux reste à 2 %.', 1)]));
    await user.click(screen.getByRole('button', { name: 'news.ai.passages_show' }));
    const passage = document.querySelector('q');
    expect(passage).toHaveTextContent('Passage 1');
    expect(passage?.parentElement?.querySelector('span')).toBeNull();
  });
});

describe('« the essentials »', () => {
  it('draws each point as a line opening the article it rests on first', () => {
    mount(
      view('digest', [point('reported', 'Le sommet s’ouvre lundi.', 2, 1)], {
        sources: [article(1), article(2)],
        covered_articles: 2,
        total_articles: 2,
      })
    );
    const line = screen.getByRole('link', { name: 'Le sommet s’ouvre lundi.' });
    // The first article CITED, not the first listed.
    expect(line).toHaveAttribute('href', '/fr/dashboard/news/article-2?revision=revision-2');
    expect(line.closest('li')?.querySelector('img')).toHaveAttribute(
      'src',
      expect.stringContaining('revision-2')
    );
  });

  it('shows the title beside a publisher named twice, and the publisher alone otherwise', () => {
    const twice = { ...article(2), source_label: 'Source 1' };
    mount(
      view('digest', [point('reported', 'Deux articles, un éditeur.', 1, 2)], {
        sources: [article(1), twice, article(3)],
        covered_articles: 3,
        total_articles: 3,
      })
    );
    const cited = within(screen.getByRole('list', { name: 'news.ai.sources' })).getAllByRole(
      'link'
    );
    expect(cited.map(link => link.textContent)).toEqual(['Source 1 Titre 1', 'Source 1 Titre 2']);
    // Read aloud, every link names its article, whatever it shows.
    expect(cited.map(link => link.getAttribute('aria-label'))).toEqual([
      'Source 1, Titre 1',
      'Source 1, Titre 2',
    ]);
  });

  it('keeps a point’s words when its article is gone, and links nothing', () => {
    mount(view('digest', [point('reported', 'Un point sans article.', 9)]));
    expect(screen.getByText('Un point sans article.')).toBeVisible();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(document.querySelector('[data-news-cover="placeholder"]')).not.toBeNull();
  });
});

describe('a figure the translation of a source could not vouch for', () => {
  const SIGN = 'news.article.figures_to_check';
  /** An article with a figure in doubt in each of these blocks. */
  const holding = (id: number, ...blocks: string[]): NewsEvidenceArticle => ({
    ...article(id),
    marks: blocks.map(block_id => ({ kind: 'figures', block_id, original: '1200人' })),
  });
  const cited = () =>
    within(screen.getByRole('list', { name: 'news.ai.sources' })).getAllByRole('listitem');

  it.each(['digest', 'compare'] as const)(
    'is said beside the source whose title holds it, and beside no other, in a %s',
    action => {
      mount(
        view(action, [point('agreement', 'Les deux annoncent un accord.', 1, 2)], {
          sources: [holding(1, 'news_title'), holding(2, 'news_preview')],
          covered_articles: 2,
          total_articles: 2,
        })
      );
      const [first, second] = cited();
      expect(within(first!).getByText(SIGN)).toBeVisible();
      // It stands beside the link, which still names its article alone.
      expect(within(first!).getByRole('link')).not.toHaveTextContent(SIGN);
      // The lead is not what a source shows of itself.
      expect(within(second!).queryByText(SIGN)).not.toBeInTheDocument();
    }
  );

  it('is said beside the passage quoted from the block that holds it, and beside no other', async () => {
    const quoted: NewsAIPoint = {
      kind: 'reported',
      text: 'L’enquête a réuni de nombreux participants.',
      quotes: [
        { article: 1, block: 'survey', quote: 'une enquête auprès de 12 000 personnes' },
        { article: 1, block: 'method', quote: 'une méthode plus précise' },
      ],
    };
    const { user } = mount(view('summarize', [quoted], { sources: [holding(1, 'survey')] }));
    expect(screen.queryByText(SIGN)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'news.ai.passages_show' }));
    const [survey, method] = [...document.querySelectorAll('q')].map(node => node.closest('li')!);
    expect(within(survey!).getByText(SIGN)).toBeVisible();
    expect(within(method!).queryByText(SIGN)).not.toBeInTheDocument();
  });

  it('is never said of a public page, whose words nobody translated', async () => {
    // The page's number is its own: an article's marks never meet its passages.
    const { user } = mount(
      view('explain', [point('context', 'La prévision avait été réduite.', 2)], {
        sources: [holding(1, 'b')],
        web: web(),
      })
    );
    await user.click(screen.getByRole('button', { name: 'news.ai.passages_show' }));
    expect(document.querySelector('q')).toHaveTextContent('Passage 2');
    expect(screen.queryByText(SIGN)).not.toBeInTheDocument();
  });
});

describe('an answer the article does not hold', () => {
  it('says so, whatever the act', () => {
    const value = view('explain', [], { web: web({ status: 'empty', sources: [] }) });
    mount({ ...value, answer: { ...value.answer!, absent: true } });
    expect(screen.getByText('news.ai.absent')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'news.ai.passages_show' })).not.toBeInTheDocument();
  });
});
