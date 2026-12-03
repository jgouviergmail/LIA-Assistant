'use client';

/**
 * CompletedSwitch — whether the done tasks are shown (ADR-369).
 *
 * One switch for the whole tasks screen, drawn wherever tasks are listed: in a list's head and
 * in every view across the lists (owner, 2026-12-02). Labelled by its own `<label>`, so the
 * word is part of its target and what a screen reader names.
 */
import { useId } from 'react';

import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

export interface CompletedSwitchProps {
  lng: Language;
  /** Whether the done tasks are shown. */
  checked: boolean;
  onCheckedChange: (shown: boolean) => void;
}

export function CompletedSwitch({ lng, checked, onCheckedChange }: CompletedSwitchProps) {
  const { t } = useTranslation(lng);
  const id = useId();
  return (
    <div className="flex items-center gap-2">
      <Switch id={id} checked={checked} onCheckedChange={onCheckedChange} />
      <Label htmlFor={id} className="text-sm">
        {t('workbench.tasks.show_completed')}
      </Label>
    </div>
  );
}
