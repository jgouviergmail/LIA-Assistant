/**
 * How the JEV screen orders its usages: one family each, the server's order inside a
 * family, and a state read from the two switches and the configuration alone.
 */
import { describe, expect, it } from 'vitest';
import { JEV_FAMILIES, groupByFamily, usageState } from '@/lib/jev-families';
import type { JevUsage, JevUsageStatus } from '@/types/jev';

function status(usage: JevUsage, over: Partial<JevUsageStatus> = {}): JevUsageStatus {
  return {
    usage,
    label_key: `settings.admin.jev.usages.${usage}`,
    llm_type: `jev_${usage}`,
    enabled: false,
    effective: false,
    readiness: 'ready',
    observes: usage.startsWith('observe_'),
    gates: [],
    qualified: true,
    ...over,
  };
}

describe('groupByFamily', () => {
  it('lists the families in the screen’s order and keeps the server’s order inside one', () => {
    const groups = groupByFamily([
      status('observe_memory'),
      status('memory_pin'),
      status('consultation_path'),
      status('hitl_rejection'),
      status('execution_mode'),
      status('email_classification'),
      status('meeting_template'),
    ]);

    expect(groups.map(group => group.family)).toEqual([...JEV_FAMILIES]);
    expect(groups[0].usages.map(item => item.usage)).toEqual([
      'consultation_path',
      'execution_mode',
    ]);
  });

  it('leaves out a family that holds nothing', () => {
    const groups = groupByFamily([status('memory_pin'), status('observe_journal')]);

    expect(groups.map(group => group.family)).toEqual(['memory', 'observation']);
  });

  it('never drops a usage the page does not know: it is listed last, on its own', () => {
    // A server newer than the page sends a usage the page's contract does not list yet.
    const unknown = 'a_usage_shipped_after_this_page' as JevUsage;
    const groups = groupByFamily([status('memory_pin', { usage: unknown }), status('memory_pin')]);

    expect(groups.map(group => group.family)).toEqual(['memory', 'other']);
    expect(groups[1].usages.map(item => item.usage)).toEqual(['a_usage_shipped_after_this_page']);
  });

  it('places every usage of the contract in a named family', () => {
    const every: JevUsage[] = [
      'meeting_template',
      'radio_verification',
      'consultation_path',
      'consultation_bounded',
      'observe_memory',
      'observe_interests',
      'observe_journal',
      'observe_open_loops',
      'hitl_exclusion',
      'memory_reference_presence',
      'hitl_rejection',
      'parameter_kind',
      'email_classification',
      'event_classification',
      'execution_mode',
      'news_categories',
      'memory_pin',
    ];
    const groups = groupByFamily(every.map(usage => status(usage)));

    expect(groups.map(group => group.family)).not.toContain('other');
    expect(groups.flatMap(group => group.usages)).toHaveLength(every.length);
  });
});

describe('usageState', () => {
  it('reads off before anything else: a switched-off usage owes no configuration', () => {
    expect(usageState(status('memory_pin', { readiness: 'missing_key' }))).toBe('off');
  });

  it('says a switched-on usage cannot run while its configuration is incomplete', () => {
    expect(usageState(status('memory_pin', { enabled: true, readiness: 'missing_price' }))).toBe(
      'unready'
    );
  });

  it('tells a usage waiting for the main switch from one that runs', () => {
    expect(usageState(status('memory_pin', { enabled: true }))).toBe('standby');
    expect(usageState(status('memory_pin', { enabled: true, effective: true }))).toBe('active');
  });
});
