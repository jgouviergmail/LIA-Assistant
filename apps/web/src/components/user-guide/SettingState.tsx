'use client';

/**
 * What a setting holds today, beside the sentence that recommends it.
 *
 * One request for a whole page (`/capabilities`, the one the settings overview
 * reads), in the words the settings overview uses. Silent while it is read, when
 * it failed, and for a setting it says nothing about: « to set up » is never a guess.
 */

import type { TFunction } from 'i18next';
import { useMemo } from 'react';

import { activeLabel } from '@/components/capabilities/capability-state';
import { useCapabilities, type CapabilityNode } from '@/hooks/useCapabilities';
import { capabilityOfSection } from '@/lib/capability-sections';
import type { SettingsSectionToken } from '@/lib/settings-sections';
import { cn } from '@/lib/utils';

/** The capabilities the account has, by their key. */
export type SettingStates = ReadonlyMap<string, CapabilityNode>;

export function useSettingStates(): SettingStates {
  const { nodes, error } = useCapabilities();
  return useMemo(
    () => new Map(error ? [] : (nodes ?? []).map(node => [node.key, node])),
    [nodes, error]
  );
}

export interface SettingStateProps {
  token: SettingsSectionToken;
  states: SettingStates;
  t: TFunction;
}

export function SettingState({ token, states, t }: SettingStateProps) {
  const capability = capabilityOfSection(token);
  const node = capability === null ? undefined : states.get(capability);
  if (!node) return null;
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 text-xs font-medium',
        node.active ? 'text-primary' : 'text-muted-foreground'
      )}
    >
      {/* The two shapes the capability map and the settings overview use. */}
      <span
        aria-hidden="true"
        className={cn(
          'h-1.5 w-1.5 shrink-0 rounded-full',
          node.active ? 'bg-primary' : 'border border-muted-foreground'
        )}
      />
      {activeLabel(t, node)}
    </span>
  );
}
