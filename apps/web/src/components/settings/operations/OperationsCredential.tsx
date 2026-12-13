'use client';

/**
 * What the Claude CLI signs in with (ADR-408).
 *
 * The panel says the credential's STATE — where it comes from, of which kind,
 * since when, whether a host can carry it — and never its value: it is
 * write-only. The form says what a person can see for themselves about a typed
 * value before the server is asked (the rule is the server's own, read with the
 * overview), and what was typed leaves the page's memory with the form.
 */

import { useId, useRef, useState, type FormEvent } from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { FormSection } from '@/components/ui/form-section';
import { Input } from '@/components/ui/input';
import { NativeSelect } from '@/components/ui/native-select';
import { useConfirm } from '@/components/ui/use-confirm';
import { useOperationsActs } from '@/hooks/useAdminOperations';
import { useArrivalFocus } from '@/hooks/useArrivalFocus';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { languageOf, type Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { formatDate } from '@/lib/format';
import { ExternalLink, KeyRound } from '@/lib/icons';
import {
  credentialProblem,
  type CredentialKind,
  type CredentialRule,
  type CredentialState,
} from '@/lib/operations';
import type { BadgeTone } from '@/lib/status-tone';

const KEYS = 'settings.admin.operations.credential';

/** An instant as an administrator reads it: day and time, in their zone. */
const DATE_TIME: Intl.DateTimeFormatOptions = { dateStyle: 'short', timeStyle: 'short' };

const KINDS: readonly CredentialKind[] = ['oauth_token', 'api_key'];

/** Set here: live. From the environment: live too, by another door. None: nothing runs. */
function stateTone(credential: CredentialState): BadgeTone {
  if (!credential.configured) return 'warning';
  return credential.source === 'database' ? 'success' : 'default';
}

function CredentialForm({
  initialKind,
  rule,
  t,
  onSaved,
  onCancel,
}: {
  initialKind: CredentialKind;
  rule: CredentialRule;
  t: TextTranslator;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const { setCredential } = useOperationsActs();
  const [kind, setKind] = useState<CredentialKind>(initialKind);
  const [value, setValue] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const howId = useId();
  const ruleId = useId();
  // Drawn in place of the button that opened it, which is gone: it takes the keyboard.
  useArrivalFocus(form, true);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;
    const seen = credentialProblem(value, rule);
    if (seen !== null) {
      setProblem(t(`${KEYS}.errors.${seen}`, { min: rule.min_chars, max: rule.max_chars }));
      return;
    }
    setSaving(true);
    const result = await setCredential(kind, value);
    setSaving(false);
    if (result === 'saved') {
      toast.success(t(`${KEYS}.saved`));
      onSaved();
    } else if (result === 'refused') {
      setProblem(t(`${KEYS}.errors.refused`));
    } else {
      toast.error(t(`${KEYS}.errors.save_failed`));
    }
  };

  return (
    <form
      ref={form}
      onSubmit={submit}
      noValidate
      className="space-y-3 rounded-lg border border-border bg-background p-3"
    >
      <div className="grid gap-3 sm:grid-cols-[minmax(0,14rem)_minmax(0,1fr)]">
        <NativeSelect
          label={t(`${KEYS}.kind_label`)}
          value={kind}
          onChange={event => setKind(event.target.value as CredentialKind)}
        >
          {KINDS.map(option => (
            <option key={option} value={option}>
              {t(`${KEYS}.kind.${option}`)}
            </option>
          ))}
        </NativeSelect>
        <Input
          label={t(`${KEYS}.value_label`)}
          type="password"
          value={value}
          onChange={event => {
            setValue(event.target.value);
            // A corrected field stops saying it is wrong.
            setProblem(null);
          }}
          error={problem ?? undefined}
          aria-describedby={`${howId} ${ruleId}`}
          maxLength={rule.max_chars + 2}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
        />
      </div>
      {/* Where a credential of this kind comes from: the vendor's own page, in the
          reader's language — LIA never mints one. */}
      <div className="space-y-1.5 text-xs text-muted-foreground">
        <p id={howId}>{t(`${KEYS}.how.${kind}`)}</p>
        <a
          href={t(`${KEYS}.doc_url.${kind}`)}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-primary hover:underline"
        >
          {t(`${KEYS}.doc.${kind}`)}
          <ExternalLink className="h-3 w-3" aria-hidden="true" />
        </a>
        <p id={ruleId}>{t(`${KEYS}.value_hint`, { min: rule.min_chars, max: rule.max_chars })}</p>
      </div>
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="outline" size="sm" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" size="sm" isLoading={saving}>
          {t(`${KEYS}.save`)}
        </Button>
      </div>
    </form>
  );
}

/**
 * Remove, for a credential set here. It leaves with that credential while it
 * still holds the keyboard the person pressed it with: the panel keeps it.
 */
function RemoveCredential({
  removing,
  t,
  onRemove,
}: {
  removing: boolean;
  t: TextTranslator;
  onRemove: () => void;
}) {
  const button = useRef<HTMLButtonElement>(null);
  useHandOnLeave(button);
  return (
    <Button
      ref={button}
      type="button"
      variant="outline"
      size="sm"
      isLoading={removing}
      onClick={onRemove}
    >
      {t(`${KEYS}.remove`)}
    </Button>
  );
}

/** What can be done with the credential while its form is closed. */
function CredentialActions({
  credential,
  replacesForm,
  removing,
  t,
  onEdit,
  onRemove,
}: {
  credential: CredentialState;
  /** Drawn in place of the form a save or a cancel closed: its first button takes the keyboard. */
  replacesForm: boolean;
  removing: boolean;
  t: TextTranslator;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const edit = useRef<HTMLButtonElement>(null);
  useArrivalFocus(edit, replacesForm);
  return (
    <div className="flex flex-wrap gap-2">
      <Button ref={edit} type="button" size="sm" onClick={onEdit}>
        {t(credential.configured ? `${KEYS}.replace` : `${KEYS}.set`)}
      </Button>
      {credential.source === 'database' && (
        <RemoveCredential removing={removing} t={t} onRemove={onRemove} />
      )}
    </div>
  );
}

export function OperationsCredential({
  credential,
  rule,
  t,
  lng,
  readerZone,
  onChanged,
}: {
  credential: CredentialState;
  /** What a credential is held to, as the server that enforces it published it. */
  rule: CredentialRule;
  t: TextTranslator;
  lng: Language;
  readerZone: string;
  /** The credential changed: whoever shows its state reads it again. */
  onChanged: () => void;
}) {
  const { clearCredential } = useOperationsActs();
  const { confirm, confirmDialog } = useConfirm();
  const [editing, setEditing] = useState(false);
  // Whether the actions below are drawn in place of the form the person just closed.
  const [formClosed, setFormClosed] = useState(false);
  const [removing, setRemoving] = useState(false);

  const closeForm = () => {
    setEditing(false);
    setFormClosed(true);
  };

  const remove = async () => {
    if (removing) return;
    const agreed = await confirm({
      title: t(`${KEYS}.remove_title`),
      description: t(`${KEYS}.remove_description`),
      confirmLabel: t(`${KEYS}.remove`),
    });
    if (!agreed) return;
    setRemoving(true);
    const removed = await clearCredential();
    setRemoving(false);
    if (!removed) {
      toast.error(t(`${KEYS}.errors.remove_failed`));
      return;
    }
    toast.success(t(`${KEYS}.removed`));
    onChanged();
  };

  return (
    <FormSection icon={KeyRound} title={t(`${KEYS}.title`)}>
      <div className="space-y-3">
        <p className="text-xs text-muted-foreground">{t(`${KEYS}.intro`)}</p>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={stateTone(credential)}>
            {t(`${KEYS}.state.${credential.source ?? 'none'}`)}
          </Badge>
          {credential.kind !== null && (
            <span className="text-sm">{t(`${KEYS}.kind.${credential.kind}`)}</span>
          )}
          {credential.updated_at !== null && (
            <span className="text-xs text-muted-foreground">
              {t(`${KEYS}.updated`, {
                date: formatDate(credential.updated_at, languageOf(lng), {
                  ...DATE_TIME,
                  timeZone: readerZone,
                }),
              })}
            </span>
          )}
        </div>
        {!credential.configured && (
          <p className="text-sm text-muted-foreground">{t(`${KEYS}.none_hint`)}</p>
        )}
        {credential.configured && !credential.usable && (
          <p className="text-sm text-warning">{t(`${KEYS}.unusable`)}</p>
        )}
        {editing ? (
          <CredentialForm
            initialKind={credential.kind ?? 'oauth_token'}
            rule={rule}
            t={t}
            onSaved={() => {
              closeForm();
              onChanged();
            }}
            onCancel={closeForm}
          />
        ) : (
          <CredentialActions
            credential={credential}
            replacesForm={formClosed}
            removing={removing}
            t={t}
            onEdit={() => setEditing(true)}
            onRemove={() => void remove()}
          />
        )}
      </div>
      {confirmDialog}
    </FormSection>
  );
}
