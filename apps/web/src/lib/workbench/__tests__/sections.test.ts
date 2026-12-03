/**
 * The pages « Tools » holds beside its connector tools: which are offered, where each stands
 * in the row, and where the reminders are opened from elsewhere.
 */
import { describe, expect, it } from 'vitest';

import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import type { AppConfig } from '@/hooks/useAppConfig';

import {
  WORKBENCH_SECTIONS,
  offeredSections,
  railEntries,
  remindersHref,
  sectionOfPathname,
  sectionPath,
} from '../sections';
import { WORKBENCH_TOOLS } from '../tools';
import type { WorkbenchToolAvailability, WorkbenchToolId } from '../types';

/** The instance's configuration, with the switches a case names. */
function config(features: Partial<AppConfig['features']>): AppConfig {
  return appConfigFixture({ features });
}

function usable(...ids: WorkbenchToolId[]): WorkbenchToolAvailability[] {
  return ids.map(tool => ({ tool, state: 'ready', provider: null, features: [], bounds: {} }));
}

const names = (entries: ReturnType<typeof railEntries>) =>
  entries.map(entry => (entry.kind === 'tool' ? entry.item.tool : `§${entry.section.id}`));

describe('the sections of « Tools »', () => {
  it('declares each one after a tool of the row: the SMS after the mail, the reminders after the tasks', () => {
    expect(WORKBENCH_SECTIONS.map(section => [section.id, section.after])).toEqual([
      ['sms', 'mail'],
      ['reminders', 'tasks'],
    ]);
    const row = WORKBENCH_TOOLS.map(tool => tool.id);
    for (const section of WORKBENCH_SECTIONS) expect(row).toContain(section.after);
  });

  it('offers nothing while the configuration is unknown', () => {
    expect(offeredSections(null)).toEqual([]);
    expect(offeredSections(undefined)).toEqual([]);
  });

  it('offers the reminders on every instance, and the SMS behind their own switch', () => {
    const ids = (features: Partial<AppConfig['features']>) =>
      offeredSections(config(features)).map(section => section.id);
    expect(ids({})).toEqual(['reminders']);
    expect(ids({ sms_enabled: true })).toEqual(['sms', 'reminders']);
  });

  it('draws each section right after the place of its tool', () => {
    const sections = offeredSections(config({ sms_enabled: true }));
    expect(names(railEntries(usable('mail', 'calendar', 'tasks', 'contacts'), sections))).toEqual([
      'mail',
      '§sms',
      'calendar',
      'tasks',
      '§reminders',
      'contacts',
    ]);
  });

  it('keeps a section at its place when the tool it follows is not usable', () => {
    const sections = offeredSections(config({}));
    // No task list connected: the reminders still stand where the tasks would.
    expect(names(railEntries(usable('mail', 'contacts'), sections))).toEqual([
      'mail',
      '§reminders',
      'contacts',
    ]);
  });

  it('reads the section a pathname shows, and no connector tool as one', () => {
    expect(sectionPath('reminders')).toBe('/dashboard/tools/reminders');
    expect(sectionOfPathname('/fr/dashboard/tools/reminders')).toBe('reminders');
    expect(sectionOfPathname('/dashboard/tools/sms/thread')).toBe('sms');
    expect(sectionOfPathname('/fr/dashboard/tools/tasks')).toBeNull();
    expect(sectionOfPathname('/fr/dashboard/tools')).toBeNull();
    expect(sectionOfPathname(null)).toBeNull();
  });
});

describe('where the reminders are opened from elsewhere', () => {
  it('is their page of the Tools where the instance offers the Tools', () => {
    expect(remindersHref('en', config({ workbench_enabled: true }))).toBe(
      '/en/dashboard/tools/reminders'
    );
  });

  it('is their section of the settings otherwise, and while the configuration is unknown', () => {
    const settings = '/en/dashboard/settings?section=reminders';
    expect(remindersHref('en', config({ workbench_enabled: false }))).toBe(settings);
    expect(remindersHref('en', null)).toBe(settings);
  });
});
