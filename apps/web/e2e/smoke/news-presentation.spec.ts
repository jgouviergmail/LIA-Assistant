/** News in the six languages: complete titles, the folded filters, and enlarged-text reflow. */
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../fixtures';
import { newsRoutes } from '../fixtures/news';
import { feedPicture } from '../fixtures/news-feed';
import {
  readingPage,
  readingView,
  readingArticle,
  readingRevision,
} from '../fixtures/news-reading';
import { keepShot } from '../fixtures/evidence';
import { prepareTheme } from './overflow-report';

const titles = {
  en: 'Twelve years of observations help researchers describe a changing coastline',
  fr: 'Douze années d’observations permettent de décrire un littoral en transformation',
  de: 'Zwölf Jahre Beobachtungen beschreiben die Veränderungen an einem Küstenabschnitt',
  es: 'Doce años de observaciones permiten describir una costa que está cambiando',
  it: 'Dodici anni di osservazioni aiutano a descrivere i cambiamenti di un tratto di costa',
  zh: '经过十二年的持续观测，研究人员描述了这一地区海岸线的变化及研究范围',
} as const;
/** The « Filters » button and the name of the layout group, as each language says them. */
const words = {
  en: ['Filters', 'Layout'],
  fr: ['Filtres', 'Présentation'],
  de: ['Filter', 'Darstellung'],
  es: ['Filtros', 'Presentación'],
  it: ['Filtri', 'Presentazione'],
  zh: ['筛选', '显示方式'],
} as const;

for (const lng of ['en', 'fr', 'de', 'es', 'it', 'zh'] as const) {
  test(`News titles, filters and reader reflow in ${lng}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const [filtersWord, layoutWord] = words[lng];
    const wire = lng === 'zh' ? 'zh-CN' : lng;
    await page.setViewportSize({ width: 390, height: 844 });
    await prepareTheme(page, 'dark');
    await authenticate({ language: lng, theme: 'dark', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes());
    const translationRequests: string[] = [];
    page.on('request', request => {
      if (request.url().includes('/news/translations')) translationRequests.push(request.url());
    });
    await mockApi([
      {
        url: '**/api/v1/news/query',
        json: {
          ...readingPage,
          language: wire,
          items: [
            { ...readingPage.items[0], has_image: true, title: titles[lng], preview: titles[lng] },
          ],
        },
      },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: route => route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(3) }),
      },
      {
        url: `**/api/v1/news/articles/${readingArticle}?*`,
        json: {
          ...readingView,
          has_image: true,
          source_language: lng,
          metadata: {
            ...readingView.metadata,
            language: wire,
            title: titles[lng],
            preview: titles[lng],
            treatment: 'original',
          },
          body: {
            ...readingView.body,
            language: wire,
            treatment: 'original',
            title: titles[lng],
            blocks: [{ id: 'one', kind: 'paragraph', text: titles[lng] }],
          },
        },
      },
      {
        url: `**/api/v1/news/articles/${readingArticle}/state`,
        json: { version: 1, read_revision_id: readingRevision, hidden: false },
      },
    ]);
    await page.goto(`/${lng}/dashboard/news`);
    const link = page.locator('main article h2 a');
    await expect(link).toBeVisible();
    const illustration = page.locator('main article img');
    await expect(illustration).toHaveJSProperty('complete', true);
    await expect(illustration).toHaveAttribute('referrerpolicy', 'no-referrer');
    expect((await link.boundingBox())!.y).toBeLessThan(844);

    // The filters fold behind one button, which keeps the keyboard when they close.
    const filters = page.getByRole('button', { name: new RegExp(`^${filtersWord}`) });
    await filters.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('region', { name: filtersWord })).toBeVisible();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('region', { name: filtersWord })).toHaveCount(0);
    await expect(filters).toBeFocused();
    // A phone draws the list or the cards: the magazine is the desk's (owner, 2026-12-03).
    await expect(page.getByRole('group', { name: layoutWord }).getByRole('button')).toHaveCount(2);

    await page.setViewportSize({ width: 320, height: 844 });
    await page.evaluate(() => {
      document.documentElement.style.fontSize = '32px';
    });
    await expect(link).toBeVisible();
    await filters.click();
    const clipped = await page.locator('main').evaluate(main =>
      [...main.querySelectorAll('a,button,h1,h2,p,select,label')]
        .filter(node => {
          const box = node.getBoundingClientRect();
          return box.width && (box.left < -1 || box.right > window.innerWidth + 1);
        })
        .map(node => ({ tag: node.tagName, text: node.textContent }))
    );
    expect(clipped).toEqual([]);
    // No label of the views or of a filter runs out of its own control.
    const escapedLabels = await page
      .locator('main [role="group"][data-cells] button, main [role="region"] button')
      .evaluateAll(controls =>
        controls
          .filter(control => {
            const bounds = control.getBoundingClientRect();
            const text = document.createRange();
            text.selectNodeContents(control);
            return [...text.getClientRects()].some(
              box => box.left < bounds.left - 1 || box.right > bounds.right + 1
            );
          })
          .map(control => control.textContent)
      );
    expect(escapedLabels).toEqual([]);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `news-${lng}-large-text.png`, { fullPage: true });
    await filters.click();

    await link.click();
    await expect(page).toHaveURL(new RegExp(`/news/${readingArticle}\\?revision=`));
    await expect(
      page.getByRole('heading', { name: titles[lng], exact: true, level: 1 })
    ).toBeVisible();
    // A text already in the reader's language is neither prepared nor labelled as translated.
    expect(translationRequests).toEqual([]);
    const readerOverflow = await page.locator('main').evaluate(main =>
      [...main.querySelectorAll('a,button,label,h1,p,time')]
        .filter(node => {
          const box = node.getBoundingClientRect();
          return box.width && (box.left < -1 || box.right > window.innerWidth + 1);
        })
        .map(node => node.textContent)
    );
    expect(readerOverflow).toEqual([]);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `news-reader-${lng}-large-text.png`, { fullPage: true });
  });
}
