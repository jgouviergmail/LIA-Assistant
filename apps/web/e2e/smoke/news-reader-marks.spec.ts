/**
 * An article whose translation holds a doubt, in the six languages: the translation stays
 * shown, and a note right after the block says what was found (ADR-402 amendment (t)).
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { test, expect, type MockRoute } from '../fixtures';
import { newsRoutes } from '../fixtures/news';
import { readingArticle, readingRevision, readingView } from '../fixtures/news-reading';
import { keepShot } from '../fixtures/evidence';
import { prepareTheme } from './overflow-report';

/** The publisher's words (Japanese), and what each reader is shown for them. */
const original = '調査には全国から1200人が参加し、そのうち3割が新しい方法を支持しました。';
const quoted = '委員会は年末までに最終的な勧告を公表します。';
const shown = {
  en: 'The survey gathered 12,000 people across the country, and 30% of them supported the new method.',
  fr: 'L’enquête a réuni 12 000 personnes dans tout le pays, dont 30 % soutiennent la nouvelle méthode.',
  de: 'An der Umfrage nahmen landesweit 12.000 Personen teil, von denen 30 % die neue Methode unterstützen.',
  es: 'La encuesta reunió a 12 000 personas de todo el país, y el 30 % de ellas apoya el nuevo método.',
  it: 'L’indagine ha coinvolto 12.000 persone in tutto il paese e il 30 % di loro sostiene il nuovo metodo.',
  zh: '这项调查在全国范围内共有12000人参加，其中30%的人支持新方法。',
} as const;
type Lng = keyof typeof shown;
/** The figure note's sentence and the language's name, as each language says them. */
const words: Record<Lng, readonly [string, string]> = {
  en: ['A figure in this translation could not be verified. Original text:', 'Japanese'],
  fr: ['Un chiffre de cette traduction n’a pas pu être vérifié. Texte d’origine :', 'japonais'],
  de: ['Eine Zahl in dieser Übersetzung konnte nicht überprüft werden. Originaltext:', 'Japanisch'],
  es: ['No se ha podido verificar una cifra de esta traducción. Texto original:', 'japonés'],
  it: [
    'Non è stato possibile verificare una cifra di questa traduzione. Testo originale:',
    'giapponese',
  ],
  zh: ['此处译文中有一个数字无法核实。原文：', '日语'],
};

/**
 * The article as the server sends it: its headline and one paragraph in doubt, one quotation.
 * Its title alone was refused for that same doubt, so the server gives the whole article's
 * view for the headline too (`article_service.read_news_article`).
 */
function markedArticle(lng: Lng): MockRoute[] {
  const wire = lng === 'zh' ? 'zh-CN' : lng;
  const body = {
    ...readingView.body,
    language: wire,
    treatment: 'translated',
    blocks: [
      { id: 'survey', kind: 'paragraph', text: shown[lng] },
      { id: 'quote', kind: 'quote', text: quoted },
      { id: 'plain', kind: 'paragraph', text: shown[lng] },
    ],
    marks: [
      { kind: 'figures', block_id: 'news_title', original },
      { kind: 'figures', block_id: 'survey', original },
      { kind: 'language', block_id: 'quote', language: 'ja' },
    ],
  };
  return [
    {
      url: `**/api/v1/news/articles/${readingArticle}?*`,
      json: {
        ...readingView,
        source_language: 'ja',
        metadata: body,
        body,
        preparations: {
          ...readingView.preparations,
          metadata: {
            state: 'refused',
            job_id: '0b9f4a53-7a0c-4e8e-9d0a-6a6a1f0f2c11',
            has_view: false,
          },
        },
      },
    },
    {
      url: `**/api/v1/news/articles/${readingArticle}/state`,
      json: { version: 1, read_revision_id: readingRevision, hidden: false },
    },
  ];
}

/** Every element of a note that holds more than it shows: its words run out of its frame. */
async function escapedFromNotes(page: Page): Promise<Array<string | null>> {
  return page.getByRole('note').evaluateAll(notes =>
    notes.flatMap(note => {
      const frame = note.getBoundingClientRect();
      return [note, ...note.querySelectorAll('*')]
        .filter(
          node =>
            node.scrollWidth > node.clientWidth + 1 ||
            [...node.getClientRects()].some(box => box.right > frame.right + 1)
        )
        .map(node => node.textContent);
    })
  );
}

for (const lng of ['en', 'fr', 'de', 'es', 'it', 'zh'] as const) {
  test(`A doubt is said right after its block in ${lng}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const [figureSentence, japanese] = words[lng];
    await page.setViewportSize({ width: 390, height: 844 });
    await prepareTheme(page, 'dark');
    await authenticate({ language: lng, theme: 'dark', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes());
    await mockApi(markedArticle(lng));
    await page.goto(`/${lng}/dashboard/news/${readingArticle}?revision=${readingRevision}`);

    // The translation stays what is shown; the publisher's words stand right after it.
    const block = page.locator('#news-block-survey');
    await expect(block).toHaveText(shown[lng]);
    const figures = page.locator('#news-block-survey + [role="note"]');
    await expect(figures).toContainText(figureSentence);
    await expect(figures.locator('[lang="ja"]')).toHaveText(original);
    // Words left as written are declared in their language, which the note names.
    await expect(page.locator('#news-block-quote')).toHaveAttribute('lang', 'ja');
    await expect(page.locator('#news-block-quote + [role="note"]')).toContainText(japanese);
    // The headline says its own; a block nothing was found in says nothing.
    await expect(page.locator('h1 + [role="note"]')).toContainText(figureSentence);
    await expect(page.getByRole('note')).toHaveCount(3);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `news-reader-marks-${lng}.png`, { fullPage: true });

    // A narrow phone at the largest text: no word runs out of its note, nor of the page.
    await page.setViewportSize({ width: 320, height: 844 });
    await page.evaluate(() => {
      document.documentElement.style.fontSize = '32px';
    });
    await expect(figures).toBeVisible();
    await keepShot(page, `news-reader-marks-${lng}-large-text.png`, { fullPage: true });
    expect(await escapedFromNotes(page)).toEqual([]);
    const overflow = await page.locator('main').evaluate(main =>
      [...main.querySelectorAll('a,button,label,h1,p,blockquote,span,time')]
        .filter(node => {
          const box = node.getBoundingClientRect();
          return box.width && (box.left < -1 || box.right > window.innerWidth + 1);
        })
        .map(node => node.textContent)
    );
    expect(overflow).toEqual([]);
  });
}

test('The act that prepares an article never runs out of a narrow phone', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 320, height: 844 });
  await prepareTheme(page, 'dark');
  await authenticate({ language: 'de', theme: 'dark', timezone: 'Europe/Paris' });
  await mockApi(newsRoutes());
  await mockApi([
    {
      url: `**/api/v1/news/articles/${readingArticle}?*`,
      json: {
        ...readingView,
        metadata: null,
        body: null,
        preparations: {
          metadata: { state: null, job_id: null, has_view: false },
          body: { state: null, job_id: null, has_view: false },
        },
      },
    },
    // Nothing could be admitted: the page says so and offers the act again.
    { url: '**/api/v1/news/translations', method: 'POST', status: 503, json: {} },
  ]);
  await page.goto(`/de/dashboard/news/${readingArticle}?revision=${readingRevision}`);
  const act = { name: 'In meiner Sprache vorbereiten' };
  const sheets = page
    .locator('main article section')
    .filter({ has: page.getByRole('button', act) });
  // The title with its lead, then the article: each offers its own preparation.
  await expect(sheets).toHaveCount(2);
  await page.evaluate(() => {
    document.documentElement.style.fontSize = '32px';
  });

  for (const sheet of await sheets.all()) {
    const frame = await sheet.boundingBox();
    const button = await sheet.getByRole('button', act).boundingBox();
    expect(button!.x + button!.width).toBeLessThanOrEqual(frame!.x + frame!.width);
  }
});

test('A note stays readable on a light sheet', async ({ page, authenticate, mockApi }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await prepareTheme(page, 'light');
  await authenticate({ language: 'fr', theme: 'light', timezone: 'Europe/Paris' });
  await mockApi(newsRoutes());
  await mockApi(markedArticle('fr'));
  await page.goto(`/fr/dashboard/news/${readingArticle}?revision=${readingRevision}`);

  await expect(page.getByRole('note')).toHaveCount(3);
  // The contrast of a small grey text over a note's wash is what a dark screen never shows.
  await expect(page.locator('html')).not.toHaveClass(/dark/);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  await keepShot(page, 'news-reader-marks-light.png', { fullPage: true });
});
