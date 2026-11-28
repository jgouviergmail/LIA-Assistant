'use client';
import { useRef, useState } from 'react';
import { Map as MapIcon, UsersRound } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { useArrivalFocus } from '@/hooks/useArrivalFocus';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { useWorldAvatar } from './useWorldAvatar';
import { WorldAvatarEditor } from './WorldAvatarEditor';
import { WorldAvatarPreview } from './WorldAvatarPreview';
import type { AvatarView } from './avatar-protocol';

interface Props {
  lng: Language;
  ownerId: string;
  onEnter(name: string): void;
}
export function WorldAdmission({ lng, ownerId, onEnter }: Props) {
  const { t } = useTranslation(lng);
  const profile = useWorldAvatar(ownerId, true);
  // A Retry the person pressed: what replaces it takes the focus.
  const [asked, setAsked] = useState(false);
  return (
    <section
      className="world-gateway border border-border bg-background"
      aria-label={t('world.title')}
    >
      <div className="world-gateway-art" aria-hidden="true">
        <MapIcon className="size-20" />
      </div>
      <div className="world-admission">
        <p className="flex items-center gap-2 text-sm font-medium text-primary">
          <UsersRound className="size-4" aria-hidden="true" />
          {t('world.session.shared')}
        </p>
        <h1 className="text-3xl font-semibold tracking-tight">{t('world.title')}</h1>
        <p className="text-sm leading-relaxed text-muted-foreground">{t('world.avatar.welcome')}</p>
        {profile.failed ? (
          <div role="alert" className="space-y-3">
            <p>{t('world.avatar.failed')}</p>
            {/* The failure stays said while its read is on its way: the Retry says so. */}
            <Button
              isLoading={profile.refreshing}
              onClick={() => {
                setAsked(true);
                void profile.refresh();
              }}
            >
              {t('world.retry')}
            </Button>
          </div>
        ) : profile.avatar ? (
          <AdmissionReady
            key={ownerId}
            lng={lng}
            value={profile.avatar}
            profile={profile}
            asked={asked}
            onEnter={onEnter}
          />
        ) : (
          <Skeleton className="h-80 w-full" />
        )}
      </div>
    </section>
  );
}
function AdmissionReady({
  lng,
  value,
  profile,
  asked,
  onEnter,
}: {
  lng: Language;
  value: AvatarView;
  profile: ReturnType<typeof useWorldAvatar>;
  /** Drawn in place of a Retry the person pressed. */
  asked: boolean;
  onEnter(name: string): void;
}) {
  const [editing, setEditing] = useState(value.needs_setup);
  const [editor, setEditor] = useState(0);
  // What the person pressed is replaced by what it opens (a Retry, Change, Cancel, a Reload):
  // from then on, what arrives takes the focus — never at the first sight of the page.
  const [handed, setHanded] = useState(asked);
  if (editing)
    return (
      <WorldAvatarEditor
        key={editor}
        lng={lng}
        initial={value}
        onboarding
        saving={profile.saving}
        save={profile.save}
        refresh={async () => {
          if (await profile.reload()) setEditor(current => current + 1);
        }}
        takeFocus={handed || editor > 0}
        onSaved={saved => onEnter(saved.public_name)}
        onCancel={
          value.needs_setup
            ? undefined
            : () => {
                setHanded(true);
                setEditing(false);
              }
        }
      />
    );
  return (
    <AdmissionSummary
      lng={lng}
      value={value}
      takeFocus={handed}
      onChange={() => {
        setHanded(true);
        setEditing(true);
      }}
      onEnter={onEnter}
    />
  );
}

/** Who enters, as the world will show them, and the two ways on. */
function AdmissionSummary({
  lng,
  value,
  takeFocus,
  onChange,
  onEnter,
}: {
  lng: Language;
  value: AvatarView;
  takeFocus: boolean;
  onChange(): void;
  onEnter(name: string): void;
}) {
  const { t } = useTranslation(lng);
  const summary = useRef<HTMLDivElement>(null);
  useArrivalFocus(summary, takeFocus);
  return (
    <div ref={summary} className="space-y-4">
      <div className="flex flex-wrap items-center justify-center gap-3 rounded-2xl border bg-muted/20 p-3">
        <WorldAvatarPreview lng={lng} appearance={value.preferences.appearance} />
        <div className="min-w-0">
          <p data-world-public-name className="break-words text-lg font-semibold">
            {value.public_name}
          </p>
          <Button variant="ghost" className="min-h-11" onClick={onChange}>
            {t('world.avatar.change')}
          </Button>
        </div>
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">{t('world.avatar.consent')}</p>
      <Button className="min-h-11 w-full" onClick={() => onEnter(value.public_name)}>
        {t('world.session.enter')}
      </Button>
    </div>
  );
}
