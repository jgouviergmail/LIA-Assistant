import { describe, expect, it } from 'vitest';

import {
  ANALYSIS_NOW,
  mailAnalysisCountsFixture,
  mailAnalysisPanelFixture,
  mailAnalysisRowFixture,
} from '@/__tests__/fixtures/mail-analysis';
import {
  analysisAtWork,
  barCounts,
  beingReanalysed,
  firstToSee,
  heldCategories,
  receivedParts,
  retried,
  sectioned,
  filed,
  withoutRow,
} from '@/lib/workbench/mail-analysis';

const row = mailAnalysisRowFixture;

describe('sectioned', () => {
  it('draws the bills and the noise apart, the rest together, each in the order sent', () => {
    const rows = [
      row({ id: 'pending', category: null, status: 'pending' }),
      row({ id: 'urgent', category: 'urgent' }),
      row({ id: 'bill', category: 'billing' }),
      row({ id: 'info', category: 'information' }),
      row({ id: 'noise', category: 'noise' }),
      // Answered before its analysis: nothing to judge, still the reader's to see.
      row({ id: 'unjudged', category: null, status: 'ready' }),
    ];

    const sections = sectioned(rows);

    expect(sections.main.map(item => item.id)).toEqual(['pending', 'urgent', 'info', 'unjudged']);
    expect(sections.billing.map(item => item.id)).toEqual(['bill']);
    expect(sections.noise.map(item => item.id)).toEqual(['noise']);
  });
});

describe('firstToSee', () => {
  it('names the most pressing mail not answered yet', () => {
    const rows = [
      row({ id: 'pending', category: null, status: 'pending' }),
      row({ id: 'answered', category: 'urgent', answered_at: '2026-11-24T08:00:00Z' }),
      row({ id: 'info', category: 'information' }),
      row({ id: 'action', category: 'action' }),
    ];

    expect(firstToSee(rows)?.id).toBe('action');
  });

  it('names none when nothing presses', () => {
    expect(firstToSee([row({ category: 'information' }), row({ category: 'noise' })])).toBeNull();
  });
});

describe('the bar counts', () => {
  const counts = mailAnalysisCountsFixture(
    { urgent: 2, action: 4, important: 0, information: 3, billing: 4, noise: 31 },
    { pending: 2 }
  );

  it('lists the categories holding a row, in their order', () => {
    expect(heldCategories(counts).map(item => item.category)).toEqual([
      'urgent',
      'action',
      'information',
      'billing',
      'noise',
    ]);
  });

  it('says how many rows the counts it has no room for hold, the pending ones included', () => {
    const { shown, others } = barCounts(counts, 3);

    expect(shown.map(item => item.count)).toEqual([2, 4, 3]);
    // 4 bills, 31 noise and 2 being analysed.
    expect(others).toBe(37);
  });
});

describe('analysisAtWork', () => {
  it('is at work while mails are analysed, a read is awaited, or mails wait for a read', () => {
    const idle = mailAnalysisPanelFixture();
    expect(analysisAtWork(idle)).toBe(false);
    // Under way: a first analysis, or another one asked of a mail analysed before.
    expect(analysisAtWork(mailAnalysisPanelFixture({ under_way: 1 }))).toBe(true);
    expect(
      analysisAtWork(
        mailAnalysisPanelFixture({
          read: { ...idle.read, requested_at: '2026-11-24T09:20:00Z' },
        })
      )
    ).toBe(true);
    expect(
      analysisAtWork(mailAnalysisPanelFixture({ read: { ...idle.read, more_to_read: true } }))
    ).toBe(true);
  });

  it('is never at work while switched off', () => {
    expect(
      analysisAtWork(
        mailAnalysisPanelFixture({
          enabled: false,
          under_way: 3,
        })
      )
    ).toBe(false);
  });
});

describe('beingReanalysed', () => {
  it('names a row analysed before and due for its sort again, and no other', () => {
    expect(beingReanalysed(row({ status: 'pending' }))).toBe(true);
    expect(beingReanalysed(row({ status: 'pending', summary: '' }))).toBe(false);
    expect(beingReanalysed(row({ status: 'sorted' }))).toBe(false);
    expect(beingReanalysed(row({ status: 'ready' }))).toBe(false);
  });
});

describe('receivedParts', () => {
  it('says the time and the day in the person’s zone and the app’s language', () => {
    // 23:30 UTC on Monday is already Tuesday in Paris: « today » there.
    expect(receivedParts('2026-11-23T23:30:00Z', ANALYSIS_NOW, 'Europe/Paris', 'fr')).toEqual({
      time: '00:30',
      day: 'aujourd’hui',
    });
    expect(receivedParts('2026-11-23T08:02:00Z', ANALYSIS_NOW, 'Europe/Paris', 'en')).toEqual({
      // As the mailbox's own list writes it: twelve hours in English.
      time: '09:02 AM',
      day: 'yesterday',
    });
  });

  it('says a weekday this week and a date before', () => {
    expect(receivedParts('2026-11-20T10:00:00Z', ANALYSIS_NOW, 'UTC', 'en').day).toBe('Friday');
    expect(receivedParts('2026-11-02T10:00:00Z', ANALYSIS_NOW, 'UTC', 'en').day).toBe('Nov 2');
  });
});

describe('the panel after an act', () => {
  const urgent = row({ id: 'urgent', category: 'urgent' });
  const failed = row({ id: 'failed', category: null, status: 'failed', error_code: 'no_answer' });
  const kept = row({ id: 'kept', category: 'important', status: 'failed' });
  const panel = mailAnalysisPanelFixture({
    rows: [failed, kept, urgent],
    counts: mailAnalysisCountsFixture({ urgent: 1, important: 1 }, { failed: 1 }),
  });

  it('takes a removed row out of the page and of the part it stood in', () => {
    const after = withoutRow(panel, 'urgent');

    expect(after.rows.map(item => item.id)).toEqual(['failed', 'kept']);
    expect(after.counts.by_category.urgent).toBe(0);
    expect([after.counts.total, after.matching]).toEqual([2, 2]);
    expect(withoutRow(panel, 'absent')).toBe(panel);
  });

  it('settles the proposal of a mail filed under a label, its row kept where it is', () => {
    const labelled = row({ id: 'urgent', category: 'urgent' });
    const proposed = mailAnalysisPanelFixture({
      rows: [{ ...labelled, label: { kind: 'label', ref: 'Label_1', name: 'Factures' } }],
      counts: mailAnalysisCountsFixture({ urgent: 1 }),
    });

    const after = filed(proposed, 'urgent');

    expect(after.rows.map(item => [item.id, item.label])).toEqual([['urgent', null]]);
    expect(after.counts).toEqual(proposed.counts);
  });

  it('takes a mail filed into a folder out of the panel: it left the inbox', () => {
    const moved = mailAnalysisPanelFixture({
      rows: [{ ...urgent, label: { kind: 'folder', ref: 'Factures/2026', name: '2026' } }, kept],
      counts: mailAnalysisCountsFixture({ urgent: 1, important: 1 }),
    });

    expect(filed(moved, 'urgent').rows.map(item => item.id)).toEqual(['kept']);
    // A row with no proposal, or no row at all, is left as it was.
    expect(filed(panel, 'urgent')).toBe(panel);
    expect(filed(panel, 'absent')).toBe(panel);
  });

  it('moves a failed row asked again to the mails being analysed', () => {
    const after = retried(panel, 'failed');

    expect(after.rows[0]).toMatchObject({ status: 'pending', error_code: null });
    expect([after.counts.failed, after.counts.pending, after.counts.total]).toEqual([0, 1, 3]);
  });

  it('keeps a categorised row in its category when it is asked again', () => {
    const after = retried(panel, 'kept');

    expect(after.rows[1].status).toBe('pending');
    expect(after.counts).toEqual(panel.counts);
  });

  it('leaves a row that did not fail as it is', () => {
    expect(retried(panel, 'urgent')).toBe(panel);
  });
});
