'use client';

/**
 * SkillKeysPanel — the keys a person keeps for one skill, or for one plugin
 * (ADR-327 amendment 2026-12-04).
 *
 * A command of the skill reads a key from an environment variable; here the
 * person says its name, the host it may travel to, the header it travels in,
 * and types the key. The key is write-only: the list shows where each one goes
 * and its last characters, never the key. It is not handed to the skill either —
 * a command holds a stand-in the proxy swaps on that host alone — which is what
 * the panel's first sentence says, because a person about to paste a secret
 * should know where it will go and what it will allow there.
 *
 * One panel for both scopes: the skill's detail sheet mounts it as one of its
 * sections, the plugin's dialog as its whole content (`standalone`). The rules
 * of a name, a host and a header are the server's (they are the proxy's): the
 * form says what a person can see for themselves, and translates the server's
 * refusals for the rest.
 *
 * One form at a time, drawn where it was asked for: in place of the row it
 * replaces the key of, or of « Add a key ». The keyboard follows the press both
 * ways: the form takes it as it opens, and whatever leaves holding it — the form
 * once saved or cancelled, a row once deleted — hands it on to what is drawn in
 * its place. The one that LEAVES hands on, never the one that arrives: this
 * panel lives in a dialog, which takes a dropped focus for itself before an
 * arrival could (measured in Chromium, 2026-12-04).
 *
 * Keeping a key is an ACT of the skills: where the instance does not offer them
 * now (`offered`, the door its screen read), or keeps no key at all (`max_keys`
 * 0), the capability goes and never the record (ADR-280) — a key kept before is
 * still listed and deleted, and nothing is typed.
 */

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { FormSection } from '@/components/ui/form-section';
import { InfoBox } from '@/components/ui/info-box';
import { Input } from '@/components/ui/input';
import { RetryButton } from '@/components/ui/retry-button';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { ListSkeleton } from '@/components/ui/skeleton';
import { focusInto } from '@/hooks/useFocusKeeper';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { useSkillKeys, type UseSkillKeysReturn } from '@/hooks/useSkillKeys';
import type { TextTranslator } from '@/i18n/types';
import { KeyRound, Pencil, Plus, Trash2 } from '@/lib/icons';
import {
  blankSkillKeyForm,
  canKeepAnother,
  replacesAKey,
  skillKeyProblem,
  type SkillKey,
  type SkillKeyForm,
  type SkillKeyProblem,
  type SkillKeyScope,
  type SkillKeysListing,
} from '@/lib/skill-keys';

const KEYS = 'settings.skills.keys';

/** The form on screen: for a key kept already (its name), or for a new one (`null`). */
interface OpenForm {
  replaces: string | null;
  initial: SkillKeyForm;
}

/** The sentence of a field's problem, with the bounds it may quote. */
function problemSentence(
  problem: SkillKeyProblem,
  listing: SkillKeysListing,
  t: TextTranslator
): string {
  return t(`${KEYS}.errors.${problem.field}_${problem.reason}`, {
    min: listing.value_min_chars,
    max: listing.value_max_chars,
    defaultValue: t(`${KEYS}.errors.${problem.field}_malformed`),
  });
}

/** One stored key: where it goes, its last characters, and the ways to change it. */
function KeyRow({
  stored,
  deleting,
  t,
  onReplace,
  onDelete,
}: {
  stored: SkillKey;
  deleting: boolean;
  t: TextTranslator;
  /** Absent where the instance keeps no key: one kept before is only deleted. */
  onReplace?: () => void;
  onDelete: () => void;
}) {
  const row = useRef<HTMLLIElement>(null);
  // Deleted while one of its controls holds the keyboard, it hands it on.
  useHandOnLeave(row);
  const actions: RowAction[] = [
    {
      key: 'delete',
      label: t(`${KEYS}.delete_aria`, { name: stored.name }),
      menuText: t(`${KEYS}.delete`),
      icon: Trash2,
      tone: 'destructive',
      loading: deleting,
      onSelect: onDelete,
    },
  ];
  if (onReplace)
    actions.unshift({
      key: 'replace',
      label: t(`${KEYS}.replace_aria`, { name: stored.name }),
      menuText: t(`${KEYS}.replace`),
      icon: Pencil,
      onSelect: onReplace,
    });
  return (
    <li
      ref={row}
      className="flex items-start justify-between gap-2 rounded-lg border border-border bg-background p-3"
    >
      {/* A name, a host or a header longer than the row breaks; ordinary words wrap whole. */}
      <div className="min-w-0 space-y-0.5 [overflow-wrap:anywhere]">
        <p className="font-mono text-sm font-medium">{stored.name}</p>
        <p className="text-xs text-muted-foreground">
          {t(`${KEYS}.row_where`, { host: stored.host, header: stored.header_name })}
        </p>
        {stored.value_hint && (
          <p className="text-xs text-muted-foreground">
            {t(`${KEYS}.row_hint`, { hint: stored.value_hint })}
          </p>
        )}
      </div>
      <RowActions
        className="shrink-0"
        menuLabel={t('common.actions_for', { name: stored.name })}
        actions={actions}
      />
    </li>
  );
}

/** The form of one key, drawn in place of what was pressed to open it. */
function KeyForm({
  replaces,
  initial,
  listing,
  saving,
  t,
  onSave,
  onCancel,
}: {
  /** The key it replaces — its name is then not the form's to change; `null`: a new key. */
  replaces: string | null;
  initial: SkillKeyForm;
  listing: SkillKeysListing;
  saving: boolean;
  t: TextTranslator;
  /** Settles with the server's refusal of a field, if it named one. */
  onSave: (form: SkillKeyForm) => Promise<SkillKeyProblem | null>;
  onCancel: () => void;
}) {
  const [form, setForm] = useState(initial);
  const [problem, setProblem] = useState<SkillKeyProblem | null>(null);
  const region = useRef<HTMLFormElement>(null);
  // The press asked for it: it comes into view and takes the keyboard — the form
  // itself, never a field (a phone would raise its keyboard unasked).
  useEffect(() => {
    const root = region.current;
    if (!root) return;
    root.scrollIntoView?.({ block: 'nearest' });
    focusInto(root);
  }, []);
  // Saved or cancelled while it holds the keyboard, it hands it on to what is drawn
  // in its place: its row, or « Add a key ».
  useHandOnLeave(region);
  const set = (field: keyof SkillKeyForm) => (event: { target: { value: string } }) => {
    setForm(current => ({ ...current, [field]: event.target.value }));
    // A corrected field stops saying it is wrong.
    setProblem(current => (current?.field === field ? null : current));
  };
  const errorOf = (field: keyof SkillKeyForm): string | undefined =>
    problem?.field === field ? problemSentence(problem, listing, t) : undefined;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;
    const seen = skillKeyProblem(form, listing);
    setProblem(seen ?? (await onSave(form)));
  };
  // A name typed again for a new key replaces the key that holds it: said before the save.
  const overwrites = replaces === null && replacesAKey(listing, form.name);
  return (
    <form
      ref={region}
      tabIndex={-1}
      aria-label={
        replaces === null ? t(`${KEYS}.add`) : t(`${KEYS}.replace_aria`, { name: replaces })
      }
      onSubmit={submit}
      noValidate
      // The margin a scroll into view leaves: the sheet's own inset, never its bare edge.
      className="scroll-my-6 space-y-3 rounded-lg border border-border bg-background p-3 focus:outline-none"
    >
      {/* Replacing is not renaming: the key's name heads its form, and is no field of it. */}
      {replaces !== null && (
        <p className="font-mono text-sm font-medium [overflow-wrap:anywhere]">{replaces}</p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {replaces === null && (
          <Input
            label={t(`${KEYS}.name_label`)}
            value={form.name}
            onChange={set('name')}
            error={errorOf('name')}
            placeholder={t(`${KEYS}.name_placeholder`)}
            maxLength={listing.name_max_chars}
            autoCapitalize="characters"
            autoComplete="off"
            spellCheck={false}
            className="font-mono"
          />
        )}
        <Input
          label={t(`${KEYS}.value_label`)}
          type="password"
          value={form.value}
          onChange={set('value')}
          error={errorOf('value')}
          autoComplete="off"
          spellCheck={false}
        />
        <Input
          label={t(`${KEYS}.host_label`)}
          value={form.host}
          onChange={set('host')}
          error={errorOf('host')}
          placeholder={t(`${KEYS}.host_placeholder`)}
          inputMode="url"
          autoCapitalize="none"
          autoComplete="off"
          spellCheck={false}
        />
        <Input
          label={t(`${KEYS}.header_label`)}
          value={form.header_name}
          onChange={set('header_name')}
          error={errorOf('header_name')}
          autoCapitalize="none"
          autoComplete="off"
          spellCheck={false}
        />
      </div>
      <p className="text-xs text-muted-foreground">{t(`${KEYS}.header_hint`)}</p>
      {overwrites && <p className="text-xs text-warning">{t(`${KEYS}.replaces_notice`)}</p>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="outline" size="sm" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" size="sm" isLoading={saving}>
          {t(replaces !== null || overwrites ? `${KEYS}.replace` : `${KEYS}.save`)}
        </Button>
      </div>
    </form>
  );
}

/** « Add a key » — drawn in place of the form it opens. */
function AddKey({
  refused,
  t,
  onAdd,
}: {
  /** The scope keeps as many keys as it may: the button says so instead of opening. */
  refused: string | null;
  t: TextTranslator;
  onAdd: () => void;
}) {
  return (
    <div className="space-y-1.5">
      <Button
        type="button"
        size="sm"
        className="gap-1.5"
        aria-disabled={refused !== null}
        onClick={() => {
          if (refused === null) onAdd();
        }}
      >
        <Plus className="h-4 w-4" aria-hidden />
        {t(`${KEYS}.add`)}
      </Button>
      {refused && <p className="text-xs text-muted-foreground">{refused}</p>}
    </div>
  );
}

/** Keeping and forgetting a key, each said to the person once it is settled. */
function useKeyActs(
  keys: UseSkillKeysReturn,
  t: TextTranslator,
  onKept: () => void
): {
  deleting: ReadonlySet<string>;
  /** Settles with the server's refusal of a field, if it named one. */
  save: (form: SkillKeyForm) => Promise<SkillKeyProblem | null>;
  remove: (name: string) => Promise<void>;
} {
  const [deleting, setDeleting] = useState<ReadonlySet<string>>(new Set());
  const save = async (form: SkillKeyForm): Promise<SkillKeyProblem | null> => {
    const result = await keys.save(form.name, {
      value: form.value.trim(),
      host: form.host.trim(),
      header_name: form.header_name.trim(),
    });
    if (result.ok) {
      toast.success(t(`${KEYS}.saved`));
      onKept();
      return null;
    }
    const refusal = result.refusal;
    if (refusal && 'field' in refusal) return refusal;
    if (refusal && 'limit' in refusal) {
      toast.error(t(`${KEYS}.errors.limit`, { max: refusal.limit }));
    } else {
      // Refused by name (the act is closed on this instance), or a failure nobody named.
      toast.error(t(`${KEYS}.errors.${refusal ? 'not_kept_here' : 'save_failed'}`));
    }
    return null;
  };
  const remove = async (name: string) => {
    setDeleting(current => new Set(current).add(name));
    const removed = await keys.remove(name);
    setDeleting(current => new Set([...current].filter(other => other !== name)));
    if (!removed) toast.error(t(`${KEYS}.errors.delete_failed`));
  };
  return { deleting, save, remove };
}

/** The keys that were read: their list, then what is drawn after it. */
function KeysRead({
  listing,
  keys,
  closed,
  t,
}: {
  listing: SkillKeysListing;
  keys: UseSkillKeysReturn;
  /** No key is kept here now: one kept before is still read and deleted, nothing is typed. */
  closed: boolean;
  t: TextTranslator;
}) {
  const [open, setOpen] = useState<OpenForm | null>(null);
  const { deleting, save, remove } = useKeyActs(keys, t, () => setOpen(null));
  // The form of a NEW key stands in place of « Add a key »; a replacement's, in place of its row.
  const addingNew = open !== null && open.replaces === null;
  const form = (current: OpenForm) => (
    <KeyForm
      replaces={current.replaces}
      initial={current.initial}
      listing={listing}
      saving={keys.saving}
      t={t}
      onSave={save}
      onCancel={() => setOpen(null)}
    />
  );
  const replacing = (stored: SkillKey) => () =>
    setOpen({
      replaces: stored.name,
      initial: { name: stored.name, value: '', host: stored.host, header_name: stored.header_name },
    });
  return (
    <div className="space-y-3" aria-busy={keys.refreshing}>
      {!listing.network_available && !closed && (
        <InfoBox className="bg-card">
          <p className="text-xs text-muted-foreground">{t(`${KEYS}.network_off`)}</p>
        </InfoBox>
      )}
      {listing.keys.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t(`${KEYS}.empty`)}</p>
      ) : (
        <ul className="space-y-2">
          {listing.keys.map(stored =>
            open?.replaces === stored.name ? (
              <li key={stored.name}>{form(open)}</li>
            ) : (
              <KeyRow
                key={stored.name}
                stored={stored}
                deleting={deleting.has(stored.name)}
                t={t}
                onReplace={closed ? undefined : replacing(stored)}
                onDelete={() => void remove(stored.name)}
              />
            )
          )}
        </ul>
      )}
      {closed ? (
        <p className="text-xs text-muted-foreground">{t(`${KEYS}.errors.not_kept_here`)}</p>
      ) : addingNew ? (
        form(open)
      ) : (
        <AddKey
          refused={
            canKeepAnother(listing) ? null : t(`${KEYS}.limit_reached`, { max: listing.max_keys })
          }
          t={t}
          onAdd={() =>
            setOpen({ replaces: null, initial: blankSkillKeyForm(listing.default_header) })
          }
        />
      )}
    </div>
  );
}

export function SkillKeysPanel({
  scope,
  t,
  offered,
  standalone = false,
}: {
  scope: SkillKeyScope;
  t: TextTranslator;
  /**
   * Whether the instance offers the skills now — the door, read by the screen
   * that mounts the panel (`capabilityAvailable(config, 'skills')`).
   */
  offered: boolean;
  /**
   * The panel is the whole content of its dialog, which names it: it draws no
   * title of its own, and says so when the instance keeps no key (a section of a
   * larger sheet has nothing to say then, and is not drawn).
   */
  standalone?: boolean;
}) {
  const keys = useSkillKeys(scope);
  const { listing } = keys;
  const closed = !offered || listing?.max_keys === 0;

  if (!standalone && closed && listing?.keys.length === 0) return null;

  const body = (
    <>
      <p className="text-xs text-muted-foreground">{t(`${KEYS}.intro_${scope.kind}`)}</p>
      {keys.loading && <ListSkeleton rows={2} label={t(`${KEYS}.loading`)} />}
      {!keys.loading && !listing && (
        <div className="space-y-2">
          <p className="text-sm text-muted-foreground">{t(`${KEYS}.errors.load_failed`)}</p>
          <RetryButton busy={keys.refreshing} onRetry={keys.refetch}>
            {t('common.retry')}
          </RetryButton>
        </div>
      )}
      {listing && <KeysRead listing={listing} keys={keys} closed={closed} t={t} />}
    </>
  );

  return standalone ? (
    <div className="min-w-0 space-y-4">{body}</div>
  ) : (
    <FormSection icon={KeyRound} title={t(`${KEYS}.title`)}>
      {body}
    </FormSection>
  );
}
