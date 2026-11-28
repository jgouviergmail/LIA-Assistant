'use client';

import { useTranslation } from 'react-i18next';
import { Switch } from '@/components/ui/switch';
import { FOCUS_KEY_ATTRIBUTE } from '@/hooks/useFocusKeeper';

interface SpaceActivationToggleProps {
  isActive: boolean;
  onToggle: () => void;
  /** The space's activation is being saved: the switch stays focusable (`Switch`'s `busy`). */
  busy?: boolean;
  /** The list's key for this switch (`useFocusKeeper`): its focus outlives a re-read. */
  focusKey?: string;
}

export function SpaceActivationToggle({
  isActive,
  onToggle,
  busy,
  focusKey,
}: SpaceActivationToggleProps) {
  const { t } = useTranslation();

  return (
    <Switch
      checked={isActive}
      onCheckedChange={onToggle}
      busy={busy}
      aria-label={isActive ? t('spaces.deactivate') : t('spaces.activate')}
      onClick={e => e.stopPropagation()}
      {...(focusKey ? { [FOCUS_KEY_ATTRIBUTE]: focusKey } : {})}
    />
  );
}
