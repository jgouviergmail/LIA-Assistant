/**
 * Native routing controls: the usages under their families, each with its state and what
 * the window says of it in sight; confirmed switches, keyboard focus, thresholds and
 * statistics behind one fold — what a threshold concludes and, where an existing
 * processing decides in JEV's place, how many answers it confirmed — and the
 * narrow-screen layout.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import { awaitStyledPage, expectNoOverflow } from './overflow-report';
import { scanPage } from '../a11y/scan';

interface Gate {
  key: string;
  kind: 'choice_confidence' | 'choice_concentration' | 'margin' | 'probability';
  scope: 'each' | 'all';
  default: number;
  minimum: number;
  maximum: number;
}

/** The gates the backend declares for the usages of this fixture (`jev_gates.py`). */
const confidence = (key: string, value: number, scope: Gate['scope'] = 'each'): Gate => ({
  key,
  kind: 'choice_confidence',
  scope,
  default: value,
  minimum: 0.5,
  maximum: 1,
});
/** A passage serves the answer from a Noul probability (the reranking's floor). */
const useful = (): Gate => ({
  key: 'useful',
  kind: 'probability',
  scope: 'each',
  default: 0.3,
  minimum: 0,
  maximum: 1,
});
/** A memory is one to have in mind from a Noul probability; 0.30 is its lowest level. */
const inMind = (): Gate => ({
  key: 'in_mind',
  kind: 'probability',
  scope: 'each',
  default: 0.6,
  minimum: 0.3,
  maximum: 1,
});
/** A fixed listing is served through two keys: the path's confidence and a Noul's margin. */
const consultation = (): Gate[] => [
  confidence('path', 0.92),
  { key: 'steering', kind: 'margin', scope: 'each', default: 0.3, minimum: 0.05, maximum: 0.5 },
];
const GATES: Record<string, Gate[]> = {
  meeting_template: [confidence('template', 0.85)],
  radio_verification: [
    {
      key: 'line_margin',
      kind: 'margin',
      scope: 'all',
      default: 0.16,
      minimum: 0.02,
      maximum: 0.4,
    },
  ],
  consultation_path: consultation(),
  consultation_bounded: consultation(),
  hitl_exclusion: [confidence('item', 0.9, 'all'), confidence('reference_scope', 0.8)],
  story_repeat: [
    { key: 'repeat', kind: 'margin', scope: 'each', default: 0.3, minimum: 0.02, maximum: 0.5 },
  ],
  psyche_appraisal: ['valence', 'energy', 'initiative', 'quality'].map(key => confidence(key, 0.8)),
  passage_rerank_observation: [useful()],
  passage_rerank: [useful()],
  memory_selection: [inMind()],
};
/** The usages the backend declares observing (`JevUsageSpec.observes`). */
const OBSERVING = new Set(['story_repeat', 'psyche_appraisal', 'passage_rerank_observation']);
/**
 * The gates whose unapplied answers an existing processing decides (`JevGate.compared`):
 * the server sends their agreement, and `null` for every other gate.
 */
const COMPARED = new Set([
  'meeting_template.template',
  'radio_verification.line_margin',
  'hitl_exclusion.item',
  'story_repeat.repeat',
  'psyche_appraisal.valence',
  'psyche_appraisal.energy',
  'psyche_appraisal.initiative',
  'psyche_appraisal.quality',
  'passage_rerank_observation.useful',
]);
/** What the window counted, per usage: how each operation ended, and how many concluded. */
const WINDOW: Record<
  string,
  { calls: number; outcomes: Record<string, number>; concluded: number }
> = {
  meeting_template: { calls: 4, outcomes: { success: 3, low_confidence: 1 }, concluded: 3 },
  psyche_appraisal: { calls: 2, outcomes: { observed: 2 }, concluded: 2 },
  memory_selection: { calls: 9, outcomes: { judged: 9 }, concluded: 9 },
};
/**
 * What a usage counted of its own work over the window (`JevUsageSpec.tallies`): over
 * its nine judged turns the memory selection added twelve memories, three of them
 * passing facts, and its additions alone reached the sensitive zone once. Every other
 * usage declares none.
 */
const TALLIES: Record<string, Record<string, number>> = {
  memory_selection: { added_facts: 12, passing_facts_recalled: 3, safety_alerts: 1 },
};
/**
 * The judgements and comparisons a gate counted, beyond the meeting template's: the
 * self-report agreed with a valence read at 0.97 and disagreed with one read at 0.62.
 */
const JUDGED: Record<string, { judged: number[]; agreed: number[]; disagreed: number[] }> = {
  'psyche_appraisal.valence': {
    judged: buckets({ 97: 1, 62: 1 }),
    agreed: buckets({ 97: 1 }),
    disagreed: buckets({ 62: 1 }),
  },
};

/** Judgements per bucket 0..100, from a sparse map. */
function buckets(entries: Record<number, number>): number[] {
  const list = new Array<number>(101).fill(0);
  for (const [bucket, count] of Object.entries(entries)) list[Number(bucket)] = count;
  return list;
}

for (const width of [1280, 320]) {
  test(`Jev routing preserves focus and preferences at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    const pageErrors: string[] = [];
    const consoleErrors: string[] = [];
    const unmatchedRequests: string[] = [];
    page.on('response', response => {
      if (response.status() === 501) unmatchedRequests.push(new URL(response.url()).pathname);
    });
    page.on('pageerror', error => pageErrors.push(error.message));
    page.on('console', message => {
      if (message.type() === 'error') consoleErrors.push(message.text());
    });
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'fr', is_superuser: true });
    let enabled = false;
    const locals: Record<string, boolean> = Object.fromEntries(
      [
        'meeting_template',
        'radio_verification',
        'consultation_path',
        'consultation_bounded',
        'hitl_exclusion',
        'story_repeat',
        'psyche_appraisal',
        'passage_rerank_observation',
        'passage_rerank',
        'memory_selection',
      ].map(usage => [usage, usage === 'meeting_template'])
    );
    const thresholds: Record<string, Record<string, number>> = {};
    const settingsBody = () => ({
      enabled,
      usages: Object.entries(locals).map(([usage, local]) => {
        const gates = (GATES[usage] ?? []).map(gate => ({
          ...gate,
          value: thresholds[usage]?.[gate.key] ?? gate.default,
        }));
        return {
          usage,
          label_key: `settings.admin.jev.usages.${usage}`,
          llm_type:
            usage === 'meeting_template'
              ? 'meeting_template_selection'
              : usage.startsWith('passage_rerank')
                ? 'jev_passage_rerank'
                : usage.startsWith('memory_selection')
                  ? 'jev_memory_selection'
                  : `jev_${usage}`,
          enabled: local,
          effective: enabled && local,
          readiness: 'ready',
          observes: OBSERVING.has(usage),
          gates,
          qualified: gates.every(gate => gate.value === gate.default),
          // The provisional observation's counter: three days and 54 searches so far.
          observation_window:
            usage === 'passage_rerank_observation'
              ? {
                  first_day: '2026-12-19',
                  days: 3,
                  required_days: 7,
                  operations: 54,
                  required_operations: 120,
                  ready: false,
                }
              : null,
        };
      }),
    });
    // The window the screen reads: the meeting template judged four times — the one
    // candidate its gate refused, at 0.84, is the template the existing selector then
    // chose —, the appraisal of the exchange observed twice, the memory selection judged
    // nine turns; every other usage counted nothing. The totals are stated as the server
    // states them, never added up by the page.
    const statisticsBody = {
      days: 30,
      since: '2026-10-10',
      calls: 15,
      cost_eur: 0.0004,
      operations: 15,
      usages: Object.keys(locals).map(usage => {
        const counted = WINDOW[usage];
        const outcomes = counted?.outcomes ?? {};
        return {
          usage,
          calls: counted?.calls ?? 0,
          cost_eur: usage === 'meeting_template' ? 0.0004 : 0,
          latency_p50_ms: usage === 'meeting_template' ? 120 : null,
          outcomes,
          operations: Object.values(outcomes).reduce((sum, count) => sum + count, 0),
          concluded: counted?.concluded ?? 0,
          tallies: TALLIES[usage] ?? {},
          gates: (GATES[usage] ?? []).map(gate => ({
            key: gate.key,
            kind: gate.kind,
            threshold: gate.default,
            buckets:
              usage === 'meeting_template'
                ? buckets({ 85: 3, 84: 1 })
                : (JUDGED[`${usage}.${gate.key}`]?.judged ?? buckets({})),
            agreement: COMPARED.has(`${usage}.${gate.key}`)
              ? {
                  agreed:
                    usage === 'meeting_template'
                      ? buckets({ 84: 1 })
                      : (JUDGED[`${usage}.${gate.key}`]?.agreed ?? buckets({})),
                  disagreed: JUDGED[`${usage}.${gate.key}`]?.disagreed ?? buckets({}),
                }
              : null,
          })),
        };
      }),
    };
    const writes: unknown[] = [];
    const thresholdWrites: unknown[] = [];
    await mockApi([
      { url: /\/api\/v1\/connectors(?:\?fresh=true)?$/, json: { connectors: [] } },
      { url: '**/api/v1/habits/presence', json: {} },
      { url: '**/api/v1/agents/runs/active', json: null },
      { url: '**/api/v1/notifications/broadcasts/unread', json: { broadcasts: [] } },
      idleNotificationStream,
      {
        url: '**/api/v1/journals/portrait',
        json: { full: null, brief: null, compiled_at: null, sources: null },
      },
      {
        url: '**/api/v1/system-settings/debug-panel-status',
        json: { enabled: false, user_access_available: false },
      },
      {
        url: '**/api/v1/admin/llm-config/jev',
        handler: async route => {
          if (route.request().method() === 'PATCH') {
            const body = route.request().postDataJSON() as {
              usage: string | null;
              enabled: boolean;
            };
            writes.push(body);
            if (body.usage === null) enabled = body.enabled;
            else locals[body.usage] = body.enabled;
          }
          await route.fulfill({ json: settingsBody() });
        },
      },
      {
        url: /\/api\/v1\/admin\/llm-config\/jev\/statistics\?days=30$/,
        json: statisticsBody,
      },
      {
        url: '**/api/v1/admin/llm-config/jev/thresholds',
        handler: async route => {
          const body = route.request().postDataJSON() as {
            usage: string;
            values: Record<string, number>;
          };
          thresholdWrites.push(body);
          thresholds[body.usage] = { ...thresholds[body.usage], ...body.values };
          await route.fulfill({ json: settingsBody() });
        },
      },
    ]);
    await page.goto('/fr/dashboard/settings?section=admin-jev');
    const section = page.locator('#settings-section-admin-jev');
    await expect(section).toBeVisible({ timeout: 60_000 });
    await awaitStyledPage(page, 'jev');
    const row = (name: string) => section.getByRole('group', { name, exact: true });
    const meeting = row('Choix automatique du modèle de compte rendu');
    const global = section.getByRole('switch', { name: 'Activer JEV', exact: true });
    const usage = section.getByRole('switch', {
      name: 'Choix automatique du modèle de compte rendu',
    });
    await expect(global).not.toBeChecked();
    await expect(usage).toBeChecked();
    // The global switch and the ten usages this fixture declares.
    await expect(section.getByRole('switch')).toHaveCount(11);

    // The usages stand under their families, in the screen's order; a family this
    // instance holds no usage of is not drawn.
    const family = (name: RegExp) => section.getByRole('region', { name });
    await expect(section.getByRole('heading', { level: 3 })).toHaveText([
      /^Pendant un tour de conversation/,
      /^Confirmations/,
      /^Contenus produits/,
      /^Observation seule/,
    ]);
    await expect(family(/^Contenus produits/).getByRole('switch')).toHaveCount(2);
    await expect(family(/^Observation seule/).getByRole('switch')).toHaveCount(3);
    // A family says how many of its usages run: none while the main switch is off.
    await expect(family(/^Contenus produits/).getByRole('heading', { level: 3 })).toContainText(
      '0 sur 2'
    );

    // Without unfolding anything: a usage's state, and what the window says of it.
    await expect(meeting.getByText('En attente de l’interrupteur général')).toBeVisible();
    await expect(meeting.getByText('4 opérations')).toBeVisible();
    await expect(meeting.getByText(/^75\s%\sconclues$/)).toBeVisible();
    await expect(meeting.getByText(/^0,0004\s€$/)).toBeVisible();
    await expect(row('Vérification factuelle radio').getByText('Désactivé')).toBeVisible();
    await expect(
      row('Vérification factuelle radio').getByText('Aucune opération sur la période.')
    ).toBeVisible();
    // The window's totals are the server's.
    const overview = section.locator('dl').first();
    await expect(overview.getByText('0 sur 10')).toBeVisible();
    // The provisional observation says where it stands, in words.
    const observed = row('Passages des espaces, observés');
    await expect(
      observed.getByText('Observation : jour 3 sur 7 · 54 observations sur 120')
    ).toBeVisible();
    // The memory selection has no observing twin: one usage, with the turn's, switched
    // off like every new one.
    await expect(section.getByText(/^Souvenirs à avoir en tête/)).toHaveCount(1);
    await expect(
      family(/^Pendant un tour de conversation/).getByRole('switch', {
        name: 'Souvenirs à avoir en tête, ajoutés',
      })
    ).not.toBeChecked();
    await keepShot(observed, `settings-jev-observation-${width}.png`);
    await expect(overview.locator('dd').nth(1)).toHaveText('15');
    await expect(overview.locator('dd').nth(2)).toHaveText(/^0,0004\s€$/);
    await expect(section.getByText('Opérations et coût sur les 30 derniers jours.')).toBeVisible();

    const radio = section.getByRole('switch', { name: 'Vérification factuelle radio' });
    await radio.click();
    await expect(radio).toBeChecked();
    await expect(usage).toBeChecked();
    await global.focus();
    await page.keyboard.press('Space');
    await expect(global).toBeChecked();
    await expect(global).toBeFocused();
    // The main switch on: the two switched-on usages run, and the screen counts them.
    await expect(meeting.getByText('Actif', { exact: true })).toBeVisible();
    await expect(overview.getByText('2 sur 10')).toBeVisible();
    await expect(family(/^Contenus produits/).getByRole('heading', { level: 3 })).toContainText(
      '2 sur 2'
    );
    await page.keyboard.press('Space');
    await expect(global).not.toBeChecked();
    await expect(usage).toBeChecked();
    expect(writes).toEqual([
      { usage: 'radio_verification', enabled: true },
      { usage: null, enabled: true },
      { usage: null, enabled: false },
    ]);

    // One fold per usage holds what it does, its thresholds and its statistics.
    await expect(section.getByText('Réglages et statistiques', { exact: true })).toHaveCount(10);
    await meeting.getByText('Réglages et statistiques', { exact: true }).click();
    await expect(meeting.getByRole('heading', { name: 'Seuils de décision' })).toBeVisible();
    await expect(meeting.getByRole('heading', { name: 'Statistiques sur 30 jours' })).toBeVisible();
    // A threshold moves one keyboard step, is named outside its record, and comes back.
    const gate = section.getByRole('group', { name: 'Modèle de compte rendu retenu' });
    const slider = gate.getByRole('slider', { name: 'Seuil : Modèle de compte rendu retenu' });
    await expect(slider).toHaveAttribute('aria-valuemin', '0.5');
    await expect(slider).toHaveAttribute('aria-valuemax', '1');
    await expect(slider).toHaveAttribute('aria-valuenow', '0.85');
    await expect(slider).toHaveAttribute('aria-valuetext', '0,85');
    // What the window's judgements conclude at the slider's position, before any save.
    const share = gate.getByText(/^À ce seuil, /);
    await expect(share).toContainText('75');
    // And what the existing selector decided of them: at 0.85 the gate applies every
    // answer it lets through, so the selector decided none of those itself.
    const confirmed = gate.getByText(/^Parmi les réponses que ce seuil laisserait passer/);
    await expect(confirmed).toContainText(
      'n’en a tranché aucune lui-même (comparaisons sur la période : 1).'
    );
    // The figure names its reference: which processing decides here, and what confirms.
    await expect(confirmed).toContainText(
      'Ici, le traitement existant est le sélecteur de modèle : il confirme quand il choisit le même modèle'
    );
    await slider.focus();
    await page.keyboard.press('ArrowLeft');
    await expect(slider).toHaveAttribute('aria-valuenow', '0.84');
    await expect(share).toContainText('100');
    // At 0.84 the threshold would let through the candidate the selector itself chose.
    await expect(confirmed).toHaveText(/a confirmé 100\s% de celles .* \(1 sur 1\)\. Ici, /);
    // Moving SIMULATES (owner request 2026-12-18): the figures follow, nothing is written.
    await expect(gate.getByText('Simulation', { exact: true })).toBeVisible();
    await expect(meeting.getByText('Hors relevé qualifié')).toHaveCount(0);
    expect(thresholdWrites).toEqual([]);
    await keepShot(gate, `settings-jev-simulation-${width}.png`);
    await gate.getByRole('button', { name: 'Appliquer' }).click();
    // Said on the row itself: a moved threshold shows without opening anything.
    await expect(meeting.getByText('Hors relevé qualifié')).toBeVisible();
    await expect(gate.getByText('Simulation', { exact: true })).toHaveCount(0);
    await expect(slider).toBeFocused();
    await gate.getByRole('button', { name: 'Rétablir le défaut' }).click();
    await expect(slider).toHaveAttribute('aria-valuenow', '0.85');
    await expect(section.getByText('Hors relevé qualifié')).toHaveCount(0);
    await expect(gate.getByRole('button', { name: 'Rétablir le défaut' })).toHaveCount(0);
    await expect(slider).toBeFocused();
    expect(thresholdWrites).toEqual([
      { usage: 'meeting_template', values: { template: 0.84 } },
      { usage: 'meeting_template', values: { template: 0.85 } },
    ]);
    // The judgements' distribution unfolds as a named figure inside the narrow column.
    const foldTitle = gate.getByText('Répartition des jugements');
    await foldTitle.click();
    // The bands' axis is sized to their labels: the bars keep a readable share of the
    // chart, and no band label is clipped at the chart's edge — for the judgements and
    // for what the existing selector decided of them, band for band. Recharts draws an
    // axis's labels in a layer of their own: the ten bands are counted, so the oracle
    // cannot pass on no label at all. A count is graduated in whole steps.
    for (const name of [
      'Jugements par niveau de confiance',
      'Réponses de JEV tranchées par le traitement existant',
    ]) {
      const figure = gate.getByRole('figure', { name });
      await expect(figure).toBeVisible();
      await expect(
        figure.locator('.recharts-yAxis-tick-labels .recharts-cartesian-axis-tick-value')
      ).toHaveCount(10);
      const geometry = await figure.evaluate(el => {
        const surface = el.querySelector('svg.recharts-surface')!.getBoundingClientRect();
        const plot = el
          .querySelector('.recharts-xAxis .recharts-cartesian-axis-line')!
          .getBoundingClientRect();
        const values = (axis: string) => [
          ...el.querySelectorAll(
            `.recharts-${axis}-tick-labels .recharts-cartesian-axis-tick-value`
          ),
        ];
        return {
          plotShare: plot.width / surface.width,
          clipped: values('yAxis').filter(
            label => label.getBoundingClientRect().left < surface.left
          ).length,
          graduations: values('xAxis').map(label => label.textContent ?? ''),
        };
      });
      expect(geometry.plotShare, name).toBeGreaterThan(0.4);
      expect(geometry.clipped, name).toBe(0);
      expect(geometry.graduations.length, name).toBeGreaterThan(1);
      expect(
        geometry.graduations.filter(text => !/^\d+$/.test(text)),
        name
      ).toEqual([]);
    }
    // The fold's title reads whole at every width, never cut by an ellipsis.
    expect(await foldTitle.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);

    // The same fold holds the window: what concluded, exactly, and how operations ended.
    await expect(meeting.getByText(/^Conclues : 3 opérations sur 4 \(75\s%\)\.$/)).toBeVisible();
    await expect(meeting.getByRole('figure', { name: 'Issues' })).toBeVisible();

    // Grounds alternate at every level: the section's card, a usage's fold on it, the
    // distribution's fold inside that one. A family is a titled rubrique, never a panel:
    // on a phone a nested panel takes the width the chart above needs.
    const grounds = await section.evaluate(card => {
      const ground = (el: Element | null | undefined) =>
        el ? getComputedStyle(el).backgroundColor : 'missing';
      const fold = card.querySelector('details[open]');
      return [ground(card), ground(fold), ground(fold?.querySelector('details'))];
    });
    expect(grounds).not.toContain('missing');
    expect(grounds[0]).not.toBe(grounds[1]);
    expect(grounds[1]).not.toBe(grounds[2]);

    // A usage that only observes: its thresholds only move what the statistics read,
    // and each gate says what the existing processing confirmed — here, the self-report the
    // answering model declared. At 0.80 the valence read at 0.97 is applied and agreed; the
    // one read at 0.62 is not, so it is not counted.
    const appraisal = row('Appréciation de l’échange à côté de l’auto-évaluation');
    await expect(appraisal.getByText(/^100\s%\sobservées$/)).toBeVisible();
    await appraisal.getByText('Réglages et statistiques', { exact: true }).click();
    await expect(appraisal.getByText(/^Cet usage observe seulement/)).toBeVisible();
    const feeling = appraisal.getByRole('group', {
      name: 'Confiance sur ce que ressent la personne',
    });
    await expect(feeling.getByRole('slider')).toHaveAttribute('aria-valuenow', '0.8');
    const confirmedFeeling = feeling.getByText(
      /^Parmi les réponses que ce seuil laisserait passer/
    );
    await expect(confirmedFeeling).toHaveText(
      /a confirmé 100\s% de celles .* \(1 sur 1\)\. Ici, le traitement existant est l’auto-évaluation déclarée par le modèle qui a répondu/
    );
    await expect(appraisal.getByRole('slider')).toHaveCount(4);

    // A usage that counts its own work says it in its fold: each sum under its name,
    // the server's figures, nothing added up by the page.
    const selection = row('Souvenirs à avoir en tête, ajoutés');
    await selection.getByText('Réglages et statistiques', { exact: true }).click();
    await expect(selection.getByText(/^Conclues : 9 opérations sur 9 \(100\s%\)\.$/)).toBeVisible();
    const sums = selection.getByRole('group', { name: 'Ce que l’usage a fait', exact: true });
    await expect(sums.getByRole('term')).toHaveText([
      'Souvenirs ajoutés',
      'Faits ponctuels rappelés',
      'Zone sensible atteinte par un ajout',
    ]);
    await expect(sums.getByRole('definition')).toHaveText(['12', '3', '1']);
    await keepShot(sums, `settings-jev-sums-${width}.png`);
    // A usage that declares none draws no such block.
    await expect(meeting.getByText('Ce que l’usage a fait')).toHaveCount(0);

    await expectNoOverflow(page, 'jev');
    await section.screenshot({ path: testInfo.outputPath(`jev-${width}.png`) });
    const { blocking, summary } = await scanPage(page, testInfo, `jev-${width}`);
    expect(blocking, summary).toEqual([]);
    await testInfo.attach('browser-errors', {
      body: JSON.stringify({ pageErrors, consoleErrors, unmatchedRequests }),
      contentType: 'application/json',
    });
    expect(pageErrors).toEqual([]);
    expect(unmatchedRequests).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });
}
