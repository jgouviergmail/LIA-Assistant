/**
 * The demo page shows what the demonstrator offers, never more (owner's direction of
 * 2026-12-20): a capture whose capability the demonstrator publishes as switched off is left
 * out, and while nothing is known only the screens every instance has stay.
 */

import { describe, expect, it } from 'vitest';

import en from '../../../../../locales/en/translation.json';
import { APPLICATION_VIEWS } from '@/lib/landing/captures';

import { DEMO_CAPTURES, capturesOffered } from '../demo-captures';

const CAPTURES = [
  { view: 'chat_selection', requires: null },
  { view: 'memory', requires: 'memory' },
  { view: 'theatre', requires: 'theatre' },
] as const;

describe('capturesOffered', () => {
  it('leaves out a capture whose capability is switched off', () => {
    const offered = capturesOffered(CAPTURES, {
      memory: { enabled: true, family: 'remember' },
      theatre: { enabled: false, family: 'practice' },
    });

    expect(offered.map(capture => capture.view)).toEqual(['chat_selection', 'memory']);
  });

  it('leaves out a capture whose capability the demonstrator does not publish', () => {
    const offered = capturesOffered(CAPTURES, { memory: { enabled: true, family: 'remember' } });

    expect(offered.map(capture => capture.view)).toEqual(['chat_selection', 'memory']);
  });

  it('keeps only the screens every instance has while nothing is known', () => {
    expect(capturesOffered(CAPTURES, null).map(capture => capture.view)).toEqual([
      'chat_selection',
    ]);
  });
});

describe('DEMO_CAPTURES', () => {
  it('names real views and real capabilities, each view once', () => {
    const views = new Set<string>(APPLICATION_VIEWS.map(view => view.key));
    const capabilities = new Set(Object.keys(en.capabilities.items));

    for (const capture of DEMO_CAPTURES) {
      expect(views).toContain(capture.view);
      // A misspelt capability would hide its capture for ever, in silence.
      if (capture.requires !== null) expect(capabilities).toContain(capture.requires);
    }
    expect(new Set(DEMO_CAPTURES.map(capture => capture.view)).size).toBe(DEMO_CAPTURES.length);
  });

  it('shows nothing a demonstrator without connected accounts cannot do', () => {
    // The demonstrator links no mail, calendar, contacts or files account (its terms, §12).
    const needsAnAccount = [
      'dashboard',
      'dashboard_actions',
      'tools',
      'tools_mail_analysis',
      'tools_calendar',
      'tools_contacts',
      'tools_files',
      'sms',
      'dossier',
      'relations',
      'connections',
    ];
    for (const view of needsAnAccount) {
      expect(DEMO_CAPTURES.map(capture => capture.view)).not.toContain(view);
    }
  });
});
