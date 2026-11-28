'use client';

import { useTranslation } from 'react-i18next';
import { MapPinned } from '@/lib/icons';
import type { usePaidMap } from '@/hooks/usePaidMap';

interface Props {
  state: ReturnType<typeof usePaidMap>['state'];
  /** Whether the person is asked: the map did not come by itself (`usePaidMap`). */
  explicit: boolean;
  /** The translated name of the act, said by the card that offers it. */
  label: string;
  onActivate: () => Promise<void>;
}

/**
 * What stands before an interactive map: nothing while it is about to come by
 * itself, a word while it loads, and the explicit way to it only where it did
 * not come (refused, unwatchable, failed).
 *
 * The explicit control stays once shown: busy or done it is `aria-disabled`,
 * never removed, so the focus of whoever pressed it is kept (the hook's own
 * guard is what refuses a second load).
 */
export function PaidMapOffer({ state, explicit, label, onActivate }: Props) {
  const { t } = useTranslation();
  if (explicit) {
    return (
      <button
        type="button"
        className="lia-route-map__activate"
        aria-disabled={state === 'loading' || state === 'ready'}
        onClick={() => void onActivate()}
      >
        <MapPinned aria-hidden="true" size={18} />
        {state === 'loading' ? t('common.loading') : label}
      </button>
    );
  }
  if (state !== 'loading') return null;
  return <span className="lia-route-map__status">{t('common.loading')}</span>;
}
