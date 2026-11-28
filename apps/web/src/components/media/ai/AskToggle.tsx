'use client';

/**
 * The way into a search in the person's own words: one square button beside the tab's
 * search, which unfolds the field under the bar. The AI costs tokens: it is asked on
 * purpose, and it takes no room on the first screen until then.
 */

import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { Sparkles } from '@/lib/icons';

interface AskToggleProps {
  open: boolean;
  /** The unfolded field's id. */
  controls: string;
  onToggle: () => void;
}

export function AskToggle({ open, controls, onToggle }: AskToggleProps) {
  const { t } = useTranslation();
  return (
    <Button
      variant="outline"
      size="icon"
      aria-expanded={open}
      aria-controls={controls}
      aria-label={t('media.ai.search.label')}
      title={t('media.ai.search.label')}
      onClick={onToggle}
      className="shrink-0"
    >
      <Sparkles className="text-primary" aria-hidden="true" />
    </Button>
  );
}
