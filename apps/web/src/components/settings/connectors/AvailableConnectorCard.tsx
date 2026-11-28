/**
 * AvailableConnectorCard component.
 * Displays an available (not connected) connector with connect button.
 * Supports mutual exclusivity blocking with warning message.
 */

'use client';

import { Button } from '@/components/ui/button';
import { Plug } from '@/lib/icons';
import { ConnectorIcon } from './ConnectorIcon';

interface AvailableConnectorCardProps {
  connectorType: string;
  label: string;
  description: string;
  onConnect: () => void;
  connectTitle?: string;
  /** Whether this connector is blocked by mutual exclusivity */
  isBlocked?: boolean;
  /** Warning message when blocked (e.g., "Service blocked because X is active") */
  blockedMessage?: string;
}

export function AvailableConnectorCard({
  connectorType,
  label,
  description,
  onConnect,
  connectTitle,
  isBlocked = false,
  blockedMessage,
}: AvailableConnectorCardProps) {
  return (
    <div className="flex items-center justify-between gap-2 p-4 border rounded-surface bg-card hover:bg-accent/50 transition-colors">
      {/* min-w-0 lets the text column wrap INSIDE the row on narrow phones —
          without it the flex track inflates to the description's intrinsic
          width and silently overflows the viewport (same mechanism as the
          landing mobile-overflow defects). */}
      <div className="flex min-w-0 items-center gap-3">
        <span className="shrink-0">
          <ConnectorIcon connectorType={connectorType} />
        </span>
        <div className="min-w-0">
          <div className="font-medium break-words">{label}</div>
          <div className="text-sm text-muted-foreground break-words">{description}</div>
          {isBlocked && blockedMessage && (
            <div className="text-xs text-warning mt-0.5 break-words">{blockedMessage}</div>
          )}
        </div>
      </div>
      <Button
        variant="ghost"
        size="icon"
        onClick={onConnect}
        disabled={isBlocked}
        className="shrink-0 text-success hover:text-success hover:bg-success/10"
        title={connectTitle}
      >
        <Plug className="h-4 w-4" />
      </Button>
    </div>
  );
}
