'use client';

import { useAuth } from '@/hooks/useAuth';
import { useTrainingMailImport } from '@/hooks/useTrainingMailImport';
import type { TrainingMailComposition } from '@/types/training';
import { Composer, type ComposerProps } from './Composer';

/** The ordinary composer receives an expiring import authority, never an automatic save. */
export function TrainingMailComposer(props: ComposerProps) {
  const source = props.target.kind === 'new' ? props.target.training : undefined;
  return source ? <OwnedTrainingComposer {...props} source={source} /> : <Composer {...props} />;
}

function OwnedTrainingComposer({
  source,
  ...props
}: ComposerProps & { source: TrainingMailComposition }) {
  const authority = useTrainingMailImport(source);
  const { user } = useAuth();
  if (user?.id !== source.owner_id || !user.is_active) return null;
  return (
    <Composer
      {...props}
      trainingImport={authority}
      autosaveMs={0}
      signatureBlock=""
      onDraftSaved={() => {
        props.onDraftSaved();
        props.onClose();
      }}
    />
  );
}
