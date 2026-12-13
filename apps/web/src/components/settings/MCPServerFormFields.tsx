'use client';

import { useId, type Dispatch, type ReactNode, type SetStateAction } from 'react';
import type { TFunction } from 'i18next';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import type { MCPServerFormSource, MCPServerFormState } from '@/lib/mcp-server-form';
import { MCPAuthenticationFields } from './MCPAuthenticationFields';
import { MCPKnownServerNotice } from './MCPKnownServerNotice';

interface Props {
  form: MCPServerFormState;
  setForm: Dispatch<SetStateAction<MCPServerFormState>>;
  editingServer: MCPServerFormSource | null;
  t: TFunction;
  descriptionAction?: ReactNode;
  /**
   * Who drives the server and when LIA asks — the settings page's own choices
   * (spec 2026-10-30 D3, D4); `null` while they cannot be offered yet. Omitted, the
   * iterative switch the assistant's card offers.
   */
  behaviorFields?: ReactNode;
}

/** Original settings fields; credentials remain local to each browser form. */
export function MCPServerFormFields({
  form,
  setForm,
  editingServer,
  t,
  descriptionAction,
  behaviorFields,
}: Props) {
  const id = useId();
  // A platform's server (ADR-413): its address and its access are the platform's to keep.
  const managed = editingServer?.auth_type === 'managed';
  return (
    <div className="space-y-4">
      {/* A known server filled the fields below (the settings' gallery, or the chat by
          its key): what it is and what to do next. An existing server is no new pick. */}
      {editingServer === null && <MCPKnownServerNotice form={form} t={t} />}

      {/* Name */}
      <div className="space-y-3">
        <Label htmlFor={`${id}-mcp-name`}>{t('settings.mcp.field_name')}</Label>
        <Input
          id={`${id}-mcp-name`}
          value={form.name}
          onChange={e => setForm(f => ({ ...f, name: e.target.value }))}
          placeholder={t('settings.mcp.field_name_placeholder')}
          maxLength={100}
        />
      </div>

      {/* URL */}
      {managed ? (
        <p className="rounded-lg border bg-muted/40 p-3 text-sm text-muted-foreground">
          {t('settings.mcp.composio.form_managed')}
        </p>
      ) : (
        <div className="space-y-3">
          <Label htmlFor={`${id}-mcp-url`}>{t('settings.mcp.field_url')}</Label>
          <Input
            id={`${id}-mcp-url`}
            value={form.url}
            onChange={e => setForm(f => ({ ...f, url: e.target.value }))}
            placeholder="https://mcp-server.example.com/mcp"
            type="url"
          />
        </div>
      )}

      {/* Domain Description */}
      <div className="space-y-3">
        <Label htmlFor={`${id}-mcp-domain-description`}>
          {t('settings.mcp.field_domain_description')}{' '}
          <span className="text-xs text-muted-foreground">({t('common.optional')})</span>
        </Label>
        <Textarea
          id={`${id}-mcp-domain-description`}
          value={form.domain_description}
          onChange={e => setForm(f => ({ ...f, domain_description: e.target.value }))}
          placeholder={t('settings.mcp.field_domain_description_placeholder')}
          maxLength={500}
          rows={2}
          className="resize-none"
        />
        <div className="flex items-center gap-2">
          <p className="text-xs text-muted-foreground flex-1">
            {t('settings.mcp.field_domain_description_help')}
          </p>
          {descriptionAction}
        </div>
      </div>

      {!managed && (
        <MCPAuthenticationFields
          id={id}
          form={form}
          setForm={setForm}
          editingServer={editingServer}
          t={t}
        />
      )}

      {/* Timeout */}
      <div className="space-y-3">
        <Label htmlFor={`${id}-mcp-timeout`}>{t('settings.mcp.field_timeout')}</Label>
        <Input
          id={`${id}-mcp-timeout`}
          value={form.timeout_seconds}
          onChange={e =>
            setForm(f => ({
              ...f,
              timeout_seconds: Math.max(5, Math.min(120, Number(e.target.value) || 30)),
            }))
          }
          type="number"
          min={5}
          max={120}
        />
      </div>

      {behaviorFields !== undefined ? (
        behaviorFields
      ) : (
        // Iterative Mode (ADR-062)
        <div className="flex items-center justify-between py-2">
          <div className="space-y-0.5">
            <Label htmlFor={`${id}-mcp-iterative-mode`} className="text-sm font-medium">
              {t('settings.mcp.field_iterative_mode')}
            </Label>
            <p className="text-xs text-muted-foreground">
              {t('settings.mcp.field_iterative_mode_help')}
            </p>
          </div>
          <Switch
            id={`${id}-mcp-iterative-mode`}
            checked={form.iterative_mode}
            onCheckedChange={checked => setForm(f => ({ ...f, iterative_mode: checked }))}
          />
        </div>
      )}
    </div>
  );
}
