import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { JevCallTrace } from '@/types/jev';
import { JevContext } from './JevContext';

const prefix = 'chat.debug_panel.jev.';

function isCompleteEmptyArray(context: JevCallTrace['context']): boolean {
  if (context.omitted_characters !== 0) return false;
  try {
    const value: unknown = JSON.parse(context.text);
    return Array.isArray(value) && value.length === 0;
  } catch {
    return false;
  }
}

function resultOrigin(call: JevCallTrace): JevCallTrace['observed_result_origin'] {
  if (call.observed_result_origin) return call.observed_result_origin;
  // Pre-origin traces used these targets/usages for their two result producers.
  if (call.action === 'observed' && call.action_target === 'existing_extraction_unchanged')
    return 'extraction_proposal';
  if (call.usage === 'event_classification' || call.usage === 'email_classification')
    return 'classification';
  return null;
}

export function JevObservedResult({ call, lng }: { call: JevCallTrace; lng: Language }) {
  const { t } = useTranslation(lng);
  if (!call.observed_result) return null;
  const origin = resultOrigin(call);
  const label =
    origin === 'classification'
      ? 'classificationResult'
      : origin === 'extraction_proposal'
        ? 'observedResult'
        : 'applicationResult';
  return (
    <div className="space-y-2 border-t pt-2">
      {origin && <p className="text-muted-foreground">{t(prefix + label + 'Help')}</p>}
      {origin === 'extraction_proposal' && call.usage === 'observe_memory' && (
        <>
          <p className="text-muted-foreground">{t(prefix + 'memoryObservationHelp')}</p>
          {isCompleteEmptyArray(call.observed_result) && (
            <p className="font-semibold">{t(prefix + 'memoryEmptyProposal')}</p>
          )}
        </>
      )}
      <JevContext context={call.observed_result} lng={lng} labelKey={label} />
    </div>
  );
}
