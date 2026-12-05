'use client';

import dynamic from 'next/dynamic';
import type { ConversationSelection } from '@/types/conversation';
import { useDebugPanelControls } from './visibility';
import { DebugPanelErrorBoundary } from './errors/DebugPanelErrorBoundary';

const Boundary = dynamic(
  () => import('./DebugObservationBoundary').then(module => module.DebugObservationBoundary),
  { ssr: false }
);

/** Only the displayed discussion renders this slot; hidden retained controllers have no observer. */
export function DebugPanelSlot({
  ownerId,
  selection,
}: {
  ownerId: string;
  selection?: ConversationSelection;
}) {
  const { visible } = useDebugPanelControls();
  if (!visible || !selection) return null;
  return (
    <DebugPanelErrorBoundary
      key={`${ownerId}:${selection.conversation_id}:${selection.conversation_revision}`}
    >
      <Boundary ownerId={ownerId} scope={selection} />
    </DebugPanelErrorBoundary>
  );
}
