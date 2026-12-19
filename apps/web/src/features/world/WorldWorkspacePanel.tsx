'use client';
import { useMemo, useRef, useState } from 'react';
import dynamic from 'next/dynamic';
import { Skeleton } from '@/components/ui/skeleton';
import { FocusWorkspace } from '@/components/focus/FocusWorkspace';
import { TheatreWorkspace } from '@/components/theatre/TheatreWorkspace';
import { LanguageWorkspace } from '@/components/language-quarter/LanguageWorkspace';
import { useAuth } from '@/hooks/useAuth';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { WorldWorkspace } from './activity-catalogue';
import { workspaceAvailable } from './activity-entry';
import type { BoardFilters } from '@/types/workboard';

function WorkspaceSkeleton() {
  return <Skeleton className="h-48 w-full" />;
}
const Relations = dynamic(
  () => import('@/components/relations/RelationsWorkspace').then(m => m.RelationsWorkspace),
  { loading: WorkspaceSkeleton }
);
const Workboard = dynamic(
  () => import('@/components/workboard/WorkboardPage').then(m => m.WorkboardPage),
  { loading: WorkspaceSkeleton }
);
const Meetings = dynamic(
  () => import('@/components/meetings/MeetingsWorkspace').then(m => m.MeetingsWorkspace),
  { loading: WorkspaceSkeleton }
);
const Meeting = dynamic(
  () => import('@/components/meetings/MeetingDetailWorkspace').then(m => m.MeetingDetailWorkspace),
  { loading: WorkspaceSkeleton }
);
const Alerts = dynamic(
  () => import('@/components/notifications/NotificationsHub').then(m => m.NotificationsHub),
  { loading: WorkspaceSkeleton }
);
const Registers = dynamic(
  () => import('@/components/effects/RegistersPage').then(m => m.RegistersPage),
  { loading: WorkspaceSkeleton }
);
const Sms = dynamic(() => import('@/components/sms/SmsArchive').then(m => m.SmsArchive), {
  loading: WorkspaceSkeleton,
});
const Spaces = dynamic(
  () => import('@/components/spaces/SpacesManager').then(m => m.SpacesManager),
  { loading: WorkspaceSkeleton }
);
const FocusedSms = dynamic(
  () => import('@/components/sms/SmsFocusedMessage').then(m => m.SmsFocusedMessage),
  { loading: WorkspaceSkeleton }
);

type WorkspacePanelProps = {
  lng: Language;
  ownerId: string;
  workspace: Exclude<WorldWorkspace, 'dashboard'>;
  venue?: import('@/types/training').LanguageVenue;
  /** The character of the quarter the person came to talk with. */
  npc?: import('./quarter-folk').FolkId;
  initialMeetingId?: string;
  initialFilters?: BoardFilters;
  initialTicketId?: string;
  initialMessageId?: string;
  initialReply?: boolean;
  onNavigate: (workspace: WorldWorkspace) => void;
  onCompose: () => void;
};

export function WorldWorkspacePanel(props: WorkspacePanelProps) {
  const { lng, ownerId, workspace } = props;
  const { user } = useAuth();
  const { config } = useAppConfig();
  const { t } = useTranslation(lng);
  const scroll = useRef<HTMLDivElement>(null);
  const scrollPort = useMemo(
    () => ({
      read: () => scroll.current?.scrollTop ?? 0,
      write: (top: number) => {
        const element = scroll.current;
        if (element) element.scrollTop = top;
      },
    }),
    []
  );
  if (user?.id !== ownerId || !user.is_active) return null;
  if (workspace !== 'language' && !workspaceAvailable(workspace, config))
    return <p role="status">{t('world.functions.unavailable')}</p>;
  return (
    <div ref={scroll} className="h-full overflow-y-auto p-1">
      <WorkspaceContent {...props} scrollPort={scrollPort} />
    </div>
  );
}

function WorkspaceContent({
  lng,
  workspace,
  onNavigate,
  onCompose,
  venue,
  npc,
  initialMeetingId,
  initialFilters,
  initialTicketId,
  initialMessageId,
  initialReply,
  scrollPort,
}: WorkspacePanelProps & { scrollPort: { read(): number; write(top: number): void } }) {
  switch (workspace) {
    case 'language':
      return <LanguageWorkspace lng={lng} venue={venue} npc={npc} />;
    case 'theatre':
      return <TheatreWorkspace lng={lng} />;
    case 'focus':
      return <FocusWorkspace lng={lng} />;
    case 'relations':
      return <Relations lng={lng} scrollPort={scrollPort} />;
    case 'workboard':
      return (
        <Workboard
          key={JSON.stringify([initialFilters, initialTicketId])}
          lng={lng}
          embedded
          initialFilters={initialFilters}
          initialTicketId={initialTicketId}
        />
      );
    case 'meetings':
      return (
        <WorldMeetings
          key={initialMeetingId ?? 'list'}
          lng={lng}
          onCompose={onCompose}
          initialMeetingId={initialMeetingId}
        />
      );
    case 'alerts':
      return <Alerts lng={lng} onOpenJournal={() => onNavigate('registers')} />;
    case 'registers':
      return <Registers lng={lng} />;
    case 'sms':
      return initialMessageId ? (
        <FocusedSms
          key={`${initialMessageId}:${initialReply ?? false}`}
          lng={lng}
          messageId={initialMessageId}
          reply={initialReply}
        />
      ) : (
        <Sms lng={lng} />
      );
    case 'spaces':
      return <Spaces />;
  }
}

function WorldMeetings({
  lng,
  onCompose,
  initialMeetingId,
}: {
  lng: Language;
  onCompose: () => void;
  initialMeetingId?: string;
}) {
  const [selected, setSelected] = useState<string | null>(initialMeetingId ?? null);
  const opener = useRef<HTMLElement | null>(null);
  const open = (id: string) => {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setSelected(id);
  };
  const back = () => {
    setSelected(null);
    requestAnimationFrame(() => {
      if (opener.current?.isConnected) opener.current.focus({ preventScroll: true });
    });
  };
  return (
    <>
      <div hidden={selected !== null}>
        <Meetings
          lng={lng}
          embedded
          active={selected === null}
          onOpenMeeting={open}
          onEmptyAction={onCompose}
        />
      </div>
      {selected && (
        <Meeting key={selected} lng={lng} id={selected} onBack={back} onOpenMeeting={setSelected} />
      )}
    </>
  );
}
