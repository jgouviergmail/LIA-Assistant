'use client';

/**
 * What an answer of the section's AI cost: its tokens and euros when it was written now, or
 * that it was served from what was kept, for nothing. Shown under every answer.
 */

import { useTranslation } from 'react-i18next';
import { LLMUsageBadge } from '@/components/ui/llm-usage-badge';
import type { MediaAiCosted } from '@/types/media';

export function MediaAiCost({ costed }: { costed: MediaAiCosted }) {
  const { t } = useTranslation();
  if (costed.costKnown === false) {
    return <p className="text-px-10 text-muted-foreground">{t('media.ai.cost.unknown')}</p>;
  }
  if (costed.held) {
    return <p className="text-px-10 text-muted-foreground">{t('media.ai.cost.held')}</p>;
  }
  return costed.usage ? (
    <LLMUsageBadge
      usage={costed.usage}
      label={t(costed.replayed ? 'media.ai.cost.original' : 'media.ai.cost.label')}
    />
  ) : null;
}
