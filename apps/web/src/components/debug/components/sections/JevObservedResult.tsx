import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { JevCallTrace } from '@/types/jev';
import { JevContext } from './JevContext';

const prefix = 'chat.debug_panel.jev.';

function resultOrigin(call: JevCallTrace): JevCallTrace['observed_result_origin'] {
  if (call.observed_result_origin) return call.observed_result_origin;
  // A trace written before the origin was stated: the two classifications reported one.
  if (call.usage === 'event_classification' || call.usage === 'email_classification')
    return 'classification';
  return null;
}

export function JevObservedResult({ call, lng }: { call: JevCallTrace; lng: Language }) {
  const { t } = useTranslation(lng);
  if (!call.observed_result) return null;
  const origin = resultOrigin(call);
  const label = origin === 'classification' ? 'classificationResult' : 'applicationResult';
  return (
    <div className="space-y-2 border-t pt-2">
      {origin && <p className="text-muted-foreground">{t(prefix + label + 'Help')}</p>}
      <JevContext context={call.observed_result} lng={lng} labelKey={label} />
    </div>
  );
}
