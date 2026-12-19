'use client';

import { useTranslation } from 'react-i18next';
import { FormSection } from '@/components/ui/form-section';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { ListSkeleton } from '@/components/ui/skeleton';
import { MessagesSquare } from '@/lib/icons';
import { MAIN_DISCUSSION, namedDiscussion, type DiscussionChoice } from '@/lib/routine-discussion';
import type { ConversationCatalogueConfig, ConversationSummary } from '@/types/conversation';

const MAIN = 'main';
const NEW = 'new';
const RECREATE = 'recreate';
const EXISTING = 'existing:';

/** The list's value for a choice. */
function selectValue(choice: DiscussionChoice): string {
  switch (choice.kind) {
    case 'existing':
      return `${EXISTING}${choice.id}`;
    case 'new':
      return NEW;
    case 'recreate':
      return RECREATE;
    case 'main':
      return MAIN;
  }
}

/** The choice a picked value names; the current one keeps what it holds (a typed name). */
function choiceOf(value: string, current: DiscussionChoice): DiscussionChoice {
  if (value.startsWith(EXISTING)) return { kind: 'existing', id: value.slice(EXISTING.length) };
  if (value === NEW) return { kind: 'new', name: current.kind === 'new' ? current.name : '' };
  if (value === RECREATE && current.kind === 'recreate') return current;
  return MAIN_DISCUSSION;
}

/** What the list says of the choice under it: one fact, as a key. */
function choiceHint(choice: DiscussionChoice, creationOffered: boolean): string {
  if (!creationOffered && (choice.kind === 'new' || choice.kind === 'recreate')) {
    return 'scheduled_actions.discussion.hint_creation_disabled';
  }
  switch (choice.kind) {
    case 'existing':
      return 'scheduled_actions.discussion.hint_existing';
    case 'recreate':
      return 'scheduled_actions.discussion.hint_recreate';
    case 'new':
      return 'scheduled_actions.discussion.hint_new';
    case 'main':
      return 'scheduled_actions.discussion.hint_main';
  }
}

interface RoutineDiscussionFieldProps {
  /** Prefix of the controls' ids — the form may be mounted more than once. */
  idPrefix: string;
  value: DiscussionChoice;
  onChange: (next: DiscussionChoice) => void;
  /** The account's side discussions, newest first; undefined until read. */
  discussions: readonly ConversationSummary[] | undefined;
  loading: boolean;
  /** The list could not be read: Main, a new name and the held one stay offered. */
  unavailable: boolean;
  /** More side discussions exist than the list holds. */
  truncated: boolean;
  /** The instance's catalogue rules; undefined while `/config` loads. */
  rules: ConversationCatalogueConfig | undefined;
  /** Why the choice cannot be saved, as a key; null when it can. */
  problem: string | null;
}

/** The places a routine may run in; the held one stays offered when the page does not hold it. */
function DiscussionOptions({
  value,
  listed,
  creationOffered,
}: {
  value: DiscussionChoice;
  listed: readonly ConversationSummary[];
  creationOffered: boolean;
}) {
  const { t } = useTranslation();
  // A held discussion the list does not hold (beyond its page, or unread) stays
  // chosen, under the name it was served with.
  const heldUnlisted =
    value.kind === 'existing' && !listed.some(row => row.id === value.id) ? value : null;
  return (
    <SelectContent>
      <SelectItem value={MAIN}>{t('chat.discussions.main')}</SelectItem>
      {value.kind === 'recreate' && (
        <SelectItem value={RECREATE}>
          {t('scheduled_actions.discussion.option_recreate', { title: value.name })}
        </SelectItem>
      )}
      {heldUnlisted && (
        <SelectItem value={`${EXISTING}${heldUnlisted.id}`}>{heldUnlisted.name ?? ''}</SelectItem>
      )}
      {listed.map(row => (
        <SelectItem key={row.id} value={`${EXISTING}${row.id}`}>
          {row.title}
        </SelectItem>
      ))}
      {(creationOffered || value.kind === 'new') && (
        <SelectItem value={NEW}>{t('scheduled_actions.discussion.option_new')}</SelectItem>
      )}
    </SelectContent>
  );
}

/** What the list says of itself and of the choice under it, each a fact of its own. */
function DiscussionHints({
  id,
  value,
  creationOffered,
  unavailable,
  truncated,
  shown,
}: {
  id: string;
  value: DiscussionChoice;
  creationOffered: boolean;
  unavailable: boolean;
  truncated: boolean;
  /** How many side discussions the list holds: the cut a truncated list states. */
  shown: number;
}) {
  const { t } = useTranslation();
  return (
    <div id={id} className="space-y-1 text-xs text-muted-foreground">
      <p>{t(choiceHint(value, creationOffered))}</p>
      <p>{t('scheduled_actions.discussion.hint_manual')}</p>
      {unavailable && <p>{t('scheduled_actions.discussion.list_unavailable')}</p>}
      {truncated && !unavailable && (
        <p>{t('scheduled_actions.discussion.list_truncated', { limit: shown })}</p>
      )}
    </div>
  );
}

/** The name of a discussion to make, and whether one already bears it. */
function NewDiscussionName({
  id,
  name,
  listed,
  maxLength,
  onChange,
}: {
  id: string;
  name: string;
  listed: readonly ConversationSummary[];
  maxLength: number | undefined;
  onChange: (next: DiscussionChoice) => void;
}) {
  const { t } = useTranslation();
  const bearer = namedDiscussion(name, listed);
  return (
    <div className="space-y-3">
      <Label htmlFor={id}>{t('scheduled_actions.discussion.new_name')}</Label>
      <Input
        id={id}
        value={name}
        maxLength={maxLength}
        onChange={event => onChange({ kind: 'new', name: event.target.value })}
        placeholder={t('scheduled_actions.discussion.new_name_placeholder')}
        aria-describedby={bearer ? `${id}-hint` : undefined}
      />
      {bearer && (
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">
          {t('scheduled_actions.discussion.hint_named')}
        </p>
      )}
    </div>
  );
}

/**
 * Where a routine runs (ADR-378 amendment 2026-12-18): Main, one of the
 * account's side discussions, or a new one created at its first run. Asked
 * after its clock, since « when » and « where » together say what happens.
 *
 * Every hint is a fact about the control it stands under, attached by
 * `aria-describedby`; the save is refused, and said here, exactly when the
 * server would refuse it (`discussionChoiceProblem`).
 */
export function RoutineDiscussionField({
  idPrefix,
  value,
  onChange,
  discussions,
  loading,
  unavailable,
  truncated,
  rules,
  problem,
}: RoutineDiscussionFieldProps) {
  const { t } = useTranslation();
  const title = t('scheduled_actions.section_where');
  if (loading && discussions === undefined) {
    return (
      <FormSection icon={MessagesSquare} title={title}>
        <ListSkeleton rows={1} label={t('common.loading')} />
      </FormSection>
    );
  }
  const listId = `${idPrefix}-discussion`;
  const listed = discussions ?? [];
  const creationOffered = rules?.creation_enabled ?? false;
  return (
    <FormSection icon={MessagesSquare} title={title}>
      <div className="space-y-3">
        <Label htmlFor={listId}>{t('scheduled_actions.discussion.label')}</Label>
        <Select value={selectValue(value)} onValueChange={next => onChange(choiceOf(next, value))}>
          <SelectTrigger id={listId} aria-describedby={`${listId}-hint`}>
            <SelectValue />
          </SelectTrigger>
          <DiscussionOptions value={value} listed={listed} creationOffered={creationOffered} />
        </Select>
        <DiscussionHints
          id={`${listId}-hint`}
          value={value}
          creationOffered={creationOffered}
          unavailable={unavailable}
          truncated={truncated}
          shown={listed.length}
        />
      </div>
      {value.kind === 'new' && (
        <NewDiscussionName
          id={`${idPrefix}-discussion-name`}
          name={value.name}
          listed={listed}
          maxLength={rules?.title_max_length}
          onChange={onChange}
        />
      )}
      {problem && (
        <p className="text-xs text-destructive" role="alert">
          {t(problem)}
        </p>
      )}
    </FormSection>
  );
}
