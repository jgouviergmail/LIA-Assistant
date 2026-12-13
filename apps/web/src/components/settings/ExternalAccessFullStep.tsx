'use client';

/**
 * The second step of a Complete key (spec 2026-11-29 §11.1, ADR-418's « stop asking » pattern).
 *
 * Before a key is made Complete, or raised to it, the person reads what LIA will no longer ask
 * for the requests that key sends — the acts the SERVER says a Complete key dispenses here
 * (`ExternalAccessView.full_dispenses`), never a list of the screen's own — what it will always
 * ask in the app, and that whoever holds the key could act in their name. When the server lists
 * no act (the operator switched permissions off), the step says that Complete behaves as
 * Standard here, and still lets the person choose it.
 */

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

const F = 'settings.external_access.full_step';

interface ExternalAccessFullStepProps {
  lng: Language;
  /** Whether the step is shown. */
  open: boolean;
  /** The acts a Complete key dispenses on this instance, as the server names them. */
  dispenses: readonly string[];
  /** The person confirmed: make the key Complete. */
  onConfirm: () => void;
  /** The person went back: nothing changes. */
  onCancel: () => void;
}

export function ExternalAccessFullStep({
  lng,
  open,
  dispenses,
  onConfirm,
  onCancel,
}: ExternalAccessFullStepProps) {
  const { t } = useTranslation(lng);
  const dispensing = dispenses.length > 0;
  return (
    <AlertDialog
      open={open}
      onOpenChange={next => {
        if (!next) onCancel();
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t(`${F}.title`)}</AlertDialogTitle>
          <AlertDialogDescription>
            {t(dispensing ? `${F}.no_longer_asks` : `${F}.behaves_as_standard`)}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div className="space-y-3 text-sm text-foreground">
          {dispensing && (
            <ul className="list-disc space-y-1 pl-5" aria-label={t(`${F}.no_longer_asks`)}>
              {dispenses.map(act => (
                <li key={act}>{t(`settings.act_authorizations.acts.${act}`)}</li>
              ))}
            </ul>
          )}
          <p>{t(`${F}.always_asks`)}</p>
          <p className="text-muted-foreground">{t(`${F}.responsible`)}</p>
        </div>
        <AlertDialogFooter>
          <AlertDialogCancel>{t(`${F}.back`)}</AlertDialogCancel>
          <AlertDialogAction onClick={onConfirm}>{t(`${F}.confirm`)}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
