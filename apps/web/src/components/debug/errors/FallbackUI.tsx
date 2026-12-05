/** A bounded, translated failure notice without raw exception details. */
import { useTranslation } from 'react-i18next';
import { AlertCircle, RefreshCw } from '@/lib/icons';
import { Button } from '@/components/ui/button';

export interface FallbackUIProps {
  onRetry?: () => void;
}
export function FallbackUI({ onRetry }: FallbackUIProps) {
  const { t } = useTranslation();
  return (
    <div
      role="status"
      className="space-y-3 rounded-surface border border-warning/30 bg-warning/10 p-4"
    >
      <p className="flex items-center gap-2 text-sm font-medium">
        <AlertCircle aria-hidden="true" className="h-4 w-4 shrink-0" />
        {t('chat.debug_panel.observation.unavailable')}
      </p>
      <p className="text-xs text-muted-foreground">{t('chat.debug_panel.observation.partial')}</p>
      {onRetry && (
        <Button variant="outline" onClick={onRetry}>
          <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />
          {t('common.retry')}
        </Button>
      )}
    </div>
  );
}
