'use client';

import { CalendarClock, GraduationCap, History, Square, Wand2 } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Disclosure } from '@/components/ui/disclosure';
import { SectionHeader } from '@/components/ui/section-header';
import type { TheatreController } from '@/hooks/useTheatre';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { admittedDialogue, canDebrief, latestDebrief } from '@/lib/language-quarter/session';
import { trainingRunBusy } from '@/lib/training-run';
import type { DebriefRecord, ImmersionProfile } from '@/types/language';
import type { TrainingAttempt } from '@/types/training';
import { LanguageDebriefReport } from './LanguageDebriefReport';

interface DebriefContext {
  api: TheatreController;
  attempt: TrainingAttempt;
  profile: ImmersionProfile;
  lng: Language;
  speak: ((text: string) => void) | null;
}

/** Asking for a debrief (one paid request) and closing the session. */
function DebriefActions({
  api,
  attempt,
  lng,
  latest,
}: Pick<DebriefContext, 'api' | 'attempt' | 'lng'> & { latest: DebriefRecord | null }) {
  const { t } = useTranslation(lng);
  const data = api.workspace.data!;
  const busy = trainingRunBusy(api);
  const offered = canDebrief(attempt) && data.feedback.available && api.canWrite;
  return (
    <div className="flex flex-wrap items-center gap-2 border-t pt-4 [&>button]:min-h-11">
      {offered && (
        <Button
          variant={latest ? 'outline' : 'default'}
          isLoading={busy}
          onClick={() => {
            if (!busy) void api.run.ask(attempt, 'feedback', data.feedback);
          }}
        >
          <Wand2 className="size-4" aria-hidden="true" />
          {t(latest ? 'languageQuarter.debrief.again' : 'languageQuarter.debrief.request')}
        </Button>
      )}
      {attempt.phase === 'review' && (
        <Button
          variant="outline"
          isLoading={api.commands.status === 'busy'}
          onClick={() => void api.control(attempt, 'close')}
        >
          <Square className="size-4" aria-hidden="true" />
          {t('languageQuarter.debrief.close')}
        </Button>
      )}
      {offered && !latest && (
        <p className="w-full text-sm text-muted-foreground">
          {t('languageQuarter.debrief.requestHint')}
        </p>
      )}
    </div>
  );
}

/** Earlier debriefs of the same session, folded, the newest first. */
function EarlierDebriefs({
  records,
  context,
  when,
}: {
  records: DebriefRecord[];
  context: DebriefContext;
  when: (instant: string) => string;
}) {
  const { attempt, profile, lng, speak } = context;
  const { t } = useTranslation(lng);
  return (
    <Disclosure
      icon={History}
      title={t('languageQuarter.debrief.earlier', { count: records.length })}
      titleClassName="whitespace-normal"
    >
      <div className="space-y-6 border-t pt-4">
        {records.map(record => (
          <section key={record.execution_id} className="space-y-3">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <CalendarClock className="size-4 shrink-0 text-primary" aria-hidden="true" />
              {t('languageQuarter.debrief.written', { date: when(record.created_at) })}
            </h3>
            <LanguageDebriefReport
              record={record}
              profile={profile}
              card={attempt.card ?? null}
              lng={lng}
              speak={speak}
              level={4}
            />
          </section>
        ))}
      </div>
    </Disclosure>
  );
}

/**
 * The debrief of a stopped session: asked for explicitly (one paid request), the newest shown
 * whole, earlier ones folded. Closing the session ends what can still be asked of it.
 */
export function LanguageDebriefPanel({
  timezone,
  ...context
}: DebriefContext & { timezone: string }) {
  const { attempt, profile, lng, speak } = context;
  const { t } = useTranslation(lng);
  const latest = latestDebrief(attempt);
  const earlier = (attempt.debriefs ?? []).slice(0, -1).reverse();
  const spoke = admittedDialogue(attempt.evidence).some(piece => piece.speaker === 'person');
  const when = (instant: string) =>
    formatDate(instant, lng, { dateStyle: 'medium', timeStyle: 'short', timeZone: timezone });
  return (
    <Card>
      <CardContent className="space-y-5 p-4 sm:p-6">
        <SectionHeader
          level={2}
          icon={GraduationCap}
          title={t('languageQuarter.debrief.title')}
          description={
            latest
              ? t('languageQuarter.debrief.written', { date: when(latest.created_at) })
              : t('languageQuarter.debrief.intro')
          }
        />
        {latest && (
          <LanguageDebriefReport
            record={latest}
            profile={profile}
            card={attempt.card ?? null}
            lng={lng}
            speak={speak}
            level={3}
          />
        )}
        {!latest && !spoke && (
          <p className="text-sm text-muted-foreground">{t('languageQuarter.debrief.nothing')}</p>
        )}
        <DebriefActions api={context.api} attempt={attempt} lng={lng} latest={latest} />
        {earlier.length > 0 && <EarlierDebriefs records={earlier} context={context} when={when} />}
      </CardContent>
    </Card>
  );
}
