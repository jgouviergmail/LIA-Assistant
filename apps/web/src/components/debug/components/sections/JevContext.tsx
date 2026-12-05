import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { JevCallTrace } from '@/types/jev';
import { useState } from 'react';
import { Braces, ChevronRight } from '@/lib/icons';
import { FactList } from '../../FactList';
import { TextBlock } from '../../FactValues';
import { isFactRecord, type FactRecord } from '../../facts';
import { formatCount } from '../../format';

function parsed(text: string): FactRecord | null {
  try {
    const value: unknown = JSON.parse(text);
    return isJsonRecord(value) ? value : null;
  } catch {
    return null;
  }
}

function isJsonRecord(value: unknown): value is FactRecord {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

/** Render source data as text only. A truncated JSON envelope stays inspectable. */
export function JevContext({
  context,
  lng,
  labelKey = 'context',
}: {
  context: JevCallTrace['context'];
  lng: Language;
  labelKey?: 'context' | 'observedResult' | 'classificationResult' | 'applicationResult';
}) {
  const { t } = useTranslation(lng);
  const [open, setOpen] = useState(false);
  const label = t('chat.debug_panel.jev.' + labelKey);
  const parts = open && context.omitted_characters === 0 ? parsed(context.text) : null;
  return (
    <details onToggle={event => setOpen(event.currentTarget.open)} className="group/context">
      <summary className="flex min-h-8 cursor-pointer list-none items-center gap-1.5 rounded-lg py-1 font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
        <ChevronRight
          className="h-3.5 w-3.5 shrink-0 text-primary transition-transform group-open/context:rotate-90"
          aria-hidden="true"
        />
        {label}
      </summary>
      {/* One scrolling box at most: the text block is the named region, never inside another. */}
      {open &&
        (!parts ? (
          <div className="mt-1">
            <TextBlock value={context.text} label={label} />
          </div>
        ) : (
          <div role="region" aria-label={label} className="mt-1 space-y-2">
            {Object.keys(parts).length ? (
              Object.entries(parts).map(([name, value]) => {
                const title = t(`chat.debug_panel.jev.${name}`, { defaultValue: name });
                return (
                  <section
                    key={name}
                    className="space-y-1.5 rounded-lg border bg-background px-2.5 py-2"
                  >
                    <h4 className="flex items-center gap-1.5 font-semibold">
                      <Braces className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
                      {title}
                    </h4>
                    {isFactRecord(value) ? (
                      <FactList facts={value} />
                    ) : (
                      <TextBlock
                        value={typeof value === 'string' ? value : JSON.stringify(value, null, 2)}
                        label={title}
                      />
                    )}
                  </section>
                );
              })
            ) : (
              <p className="text-muted-foreground">
                {t('chat.debug_panel.observation.overview.noItems')}
              </p>
            )}
          </div>
        ))}
      {context.source_limited && (
        <p className="text-xs text-warning">{t('chat.debug_panel.observation.partialEvent')}</p>
      )}
      {context.omitted_characters > 0 && (
        <div className="space-y-1 text-muted-foreground">
          <p>
            {t('chat.debug_panel.jev.truncated', {
              omitted: formatCount(context.omitted_characters, lng),
              total: formatCount(context.original_characters, lng),
            })}
          </p>
          {labelKey === 'context' && <p>{t('chat.debug_panel.jev.contextDisplayHelp')}</p>}
        </div>
      )}
    </details>
  );
}
