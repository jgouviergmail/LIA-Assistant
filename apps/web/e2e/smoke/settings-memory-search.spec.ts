/**
 * The search over every memory, as a person meets it in a real browser (owner request
 * 2026-12-12): words typed at the head of the memory screen replace its parts with what
 * they find — the rules, the facts that last, the facts that pass, what was said, LIA's
 * journal — each part with its exact count, the words marked whatever their accents, a
 * part paged further on demand, the journal reached by one link; the field cleared, the
 * parts come back. Controlled API traffic only; a phone and a desktop, light and dark.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import { surfaceRoutes } from '../fixtures/settings-surfaces';
import { scanPage } from '../a11y/scan';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';

const SEARCH = /\/api\/v1\/memories\/search(?:\?.*)?$/;
const FURTHER = /\/api\/v1\/memories\/search\/passing(?:\?.*)?$/;

function memory(id: number, content: string, over: Record<string, unknown> = {}) {
  return {
    id: `00000000-0000-4000-8000-${String(500 + id).padStart(12, '0')}`,
    content,
    category: 'event',
    emotional_weight: 0,
    trigger_topic: '',
    usage_nuance: '',
    importance: 0.5,
    created_at: '2026-12-10T08:00:00Z',
    updated_at: null,
    pinned: false,
    usage_count: 0,
    last_accessed_at: null,
    context_biometric: null,
    fades_at: '2027-06-08T08:00:00Z',
    ...over,
  };
}

/** What `GET /memories/search` answers for « velo »: every part, as the server sends it. */
const FOUND = {
  query: 'velo',
  directives: {
    items: [
      memory(1, 'Toujours me parler de vélo en kilomètres', {
        category: 'procedural',
        pinned: true,
        fades_at: null,
      }),
    ],
    total: 1,
  },
  lasting: {
    items: [
      memory(2, 'Mon VÉLO est un gravel bleu', {
        category: 'personal',
        pinned: true,
        fades_at: null,
      }),
    ],
    total: 1,
  },
  passing: {
    items: [
      // An unpinned fact's nuance is a muted line: its mark is scanned too.
      memory(3, 'Réviser le vélo avant la sortie', {
        usage_nuance: 'Le vélo passe avant le reste',
      }),
      memory(4, 'Acheter une chambre à air de vélo'),
    ],
    total: 3,
  },
  exchanges: {
    items: [
      {
        id: '00000000-0000-4000-8000-000000000601',
        author: 'person',
        written_at: '2026-12-11T19:00:00Z',
        words: 'Je répare mon velo ce soir',
        cut_before: false,
        cut_after: false,
        automated: false,
      },
    ],
    total: 1,
  },
  journal: {
    items: [
      {
        id: '00000000-0000-4000-8000-000000000701',
        theme: 'user_observations',
        title: 'Le vélo compte',
        content: 'Ses sorties à vélo le détendent après le travail.',
        mood: 'reflective',
        status: 'archived',
        source: 'conversation',
        personality_code: null,
        char_count: 48,
        search_hints: null,
        injection_count: 0,
        last_injected_at: null,
        confidence: 'medium',
        evidence_count: 0,
        contradiction_count: 0,
        revision: 1,
        level: 'L1',
        created_at: '2026-12-09T07:00:00Z',
        updated_at: '2026-12-09T07:00:00Z',
      },
    ],
    total: 1,
  },
};

const samples = [
  { width: 1280, theme: 'light' },
  { width: 390, theme: 'dark' },
  { width: 320, theme: 'oled' },
] as const;

for (const sample of samples) {
  test(`one search over every memory at ${sample.width}px ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: 'fr', theme: sample.theme });
    const asked: string[] = [];
    await mockApi([
      ...surfaceRoutes,
      idleNotificationStream,
      {
        url: FURTHER,
        handler: async route => {
          asked.push(`passing?${new URL(route.request().url()).searchParams}`);
          await route.fulfill({
            json: { items: [memory(5, 'Gonfler les pneus du vélo')], total: 3 },
          });
        },
      },
      {
        url: SEARCH,
        handler: async route => {
          asked.push(`search?${new URL(route.request().url()).searchParams}`);
          await route.fulfill({ json: FOUND });
        },
      },
    ]);
    await page.goto('/fr/dashboard/settings?section=memories');
    await awaitStyledPage(page, 'Memory search');

    const section = page.locator('#settings-section-memories');
    const field = section.getByRole('searchbox', { name: 'Chercher dans toutes les mémoires' });
    await expect(field).toBeVisible();
    await expect(section.locator('details > summary').first()).toBeVisible();
    // One character is fewer than the API reads: nothing is asked, the parts stay.
    await field.fill('v');
    await expect(section.locator('details > summary').first()).toBeVisible();
    expect(asked).toEqual([]);

    await field.fill('velo');
    const results = section.getByRole('region', { name: 'Résultats de la recherche' });
    await expect(results).toBeVisible();
    await expect(section.locator('details')).toHaveCount(0);
    expect(asked).toEqual(['search?q=velo']);
    await expect(results.getByRole('status')).toHaveText('7 résultats');
    await expect(results.getByRole('heading')).toHaveText([
      'Règles et directives',
      'Faits pérennes',
      'Faits ponctuels',
      "Ce qui s'est dit",
      'Journal de LIA',
    ]);
    // The words are marked where they stand, whatever their case and accents.
    await expect(results.locator('mark').first()).toHaveText('vélo');
    await expect(results.getByText('Mon VÉLO est un gravel bleu')).toBeVisible();
    await expect(results.getByText('Archivée')).toBeVisible();
    await expect(results.getByRole('link', { name: 'Ouvrir le journal' })).toHaveAttribute(
      'href',
      '/fr/dashboard/settings?section=journals'
    );
    await expectNoOverflow(page, `Memory search at ${sample.width}px`);
    await page.screenshot({
      path: test.info().outputPath(`memory-search-${sample.width}-${sample.theme}.png`),
      fullPage: true,
    });

    // A part is read further by keyboard; the control leaves with the last page.
    const more = results.getByRole('button', { name: 'Voir la suite (2 sur 3)' });
    await more.focus();
    await page.keyboard.press('Enter');
    await expect(results.getByText('Gonfler les pneus du vélo')).toBeVisible();
    await expect(more).toHaveCount(0);
    expect(asked.at(-1)).toBe('passing?q=velo&offset=2');
    expect(await page.evaluate(() => document.activeElement === document.body)).toBe(false);

    const scan = await scanPage(page, test.info(), `memory search ${sample.theme}`);
    expect(scan.blocking, scan.summary).toEqual([]);

    // The field cleared, the parts come back.
    await section.getByRole('button', { name: 'Effacer la recherche' }).click();
    await expect(section.locator('details > summary').first()).toBeVisible();
    await expect(results).toHaveCount(0);
  });
}
