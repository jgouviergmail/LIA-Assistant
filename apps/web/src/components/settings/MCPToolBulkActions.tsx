'use client';

import type { TFunction } from 'i18next';

import { Button } from '@/components/ui/button';
import { usePressedButton } from '@/hooks/usePressedButton';
import {
  BellOff,
  MessageCircleQuestion,
  RotateCcw,
  ToggleLeft,
  ToggleRight,
  type LucideIcon,
} from '@/lib/icons';
import type { MCPToolChoice, MCPToolsCommon } from '@/lib/mcp-behavior';

const PREFIX = 'settings.mcp.behavior.bulk';

/** The actions applied to every tool, each named by its key under `PREFIX`. */
type BulkKey = 'use_all' | 'use_none' | 'always' | 'never' | 'default';

/** One action for every tool: its words, its glyph, whether it would change nothing. */
interface BulkAction {
  key: BulkKey;
  icon: LucideIcon;
  idle: boolean;
  act: () => unknown;
}

function ActionRow({
  label,
  actions,
  busy,
  t,
}: {
  label: string;
  actions: readonly BulkAction[];
  busy: boolean;
  t: TFunction;
}) {
  const press = usePressedButton<BulkKey>(busy);
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {actions.map(({ key, icon: Icon, idle, act }) => (
        <Button key={key} variant="outline" size="sm" {...press(key, act, idle)}>
          <Icon aria-hidden="true" />
          {t(`${PREFIX}.${key}`)}
        </Button>
      ))}
    </div>
  );
}

/**
 * What applies one value to every tool of a server (owner request 2026-12-18): « use all »
 * and « use none » where the tools can be switched, « always ask », « never ask » and « by
 * default » where their confirmation can be chosen. A press that would change nothing is
 * refused, focusable, and only the pressed button spins while its change is saved.
 */
export function MCPToolBulkActions({
  common,
  onAllEnabled,
  onAllChoice,
  busy = false,
  t,
}: {
  /** What every tool shares now, the form's unsaved changes applied. */
  common: MCPToolsCommon;
  onAllEnabled?: (enabled: boolean) => unknown;
  onAllChoice?: (choice: MCPToolChoice | null) => unknown;
  /** A change of every tool is being saved. */
  busy?: boolean;
  t: TFunction;
}) {
  if (!onAllEnabled && !onAllChoice) return null;
  return (
    <div className="space-y-2">
      {onAllEnabled && (
        <ActionRow
          label={t(`${PREFIX}.use_label`)}
          busy={busy}
          t={t}
          actions={[
            {
              key: 'use_all',
              icon: ToggleRight,
              idle: common.enabled === 'all',
              act: () => onAllEnabled(true),
            },
            {
              key: 'use_none',
              icon: ToggleLeft,
              idle: common.enabled === 'none',
              act: () => onAllEnabled(false),
            },
          ]}
        />
      )}
      {onAllChoice && (
        <ActionRow
          label={t(`${PREFIX}.choice_label`)}
          busy={busy}
          t={t}
          actions={[
            {
              key: 'always',
              icon: MessageCircleQuestion,
              idle: common.choice === 'always',
              act: () => onAllChoice('always'),
            },
            {
              key: 'never',
              icon: BellOff,
              idle: common.choice === 'never',
              act: () => onAllChoice('never'),
            },
            {
              key: 'default',
              icon: RotateCcw,
              idle: common.choice === null,
              act: () => onAllChoice(null),
            },
          ]}
        />
      )}
    </div>
  );
}
