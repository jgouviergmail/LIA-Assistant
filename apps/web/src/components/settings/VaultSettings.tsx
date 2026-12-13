'use client';

/**
 * Settings › Vault (ADR-419): the site logins the person keeps for LIA to sign in with.
 *
 * Every kept login is listed by its site and its identifier, never its password, which no
 * answer carries back; one whose seals no longer open is said so, to be replaced or deleted.
 * A login is kept here — a site (a host or any address on it), an identifier, a password and,
 * if the person wishes, the site's authenticator key (A3) — and the form is cleared once it is
 * kept. Its identifier, password or key is replaced in its row (the key may be forgotten), and
 * it is deleted at once. With the operator's switch off the logins stay listed and deletable,
 * and none is kept or replaced. The words come from `settings.vault`.
 */

import { useId, useState } from 'react';

import { SettingsSection } from '@/components/settings/SettingsSection';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { RetryButton } from '@/components/ui/retry-button';
import { RowActions } from '@/components/ui/row-actions';
import { Skeleton } from '@/components/ui/skeleton';
import { useVault, type VaultState } from '@/hooks/useVault';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { getApiErrorCode } from '@/lib/api-error';
import { formatDate } from '@/lib/format';
import { KeyRound, Pencil, Trash2, TriangleAlert } from '@/lib/icons';
import type { BaseSettingsProps } from '@/types/settings';
import type { VaultLogin, VaultLoginKeep, VaultLoginReplace, VaultPage } from '@/types/vault';

const SECTION = 'settings.vault';
/** The refusals the server names (`vault/errors.py`); anything else is said generally. */
const REFUSALS = new Set([
  'vault_disabled',
  'vault_site_unreadable',
  'vault_site_already_kept',
  'vault_full',
  'vault_authenticator_unreadable',
]);
/** A typed site, identifier or password is never corrected, capitalised or remembered here. */
const VERBATIM = { autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false } as const;

function refusalOf(error: unknown): string {
  const code = getApiErrorCode(error);
  return code && REFUSALS.has(code) ? code : 'generic';
}

/** What a replacement changes: an identifier other than the kept one, a typed password or
 * key, or the key forgotten. */
function changeOf(
  login: VaultLogin,
  typed: { username: string; password: string; key: string; forget: boolean }
): VaultLoginReplace {
  const change: VaultLoginReplace = {};
  const trimmed = typed.username.trim();
  if (trimmed && trimmed !== login.username) change.username = trimmed;
  if (typed.password) change.password = typed.password;
  if (typed.key.trim()) change.authenticator_key = typed.key.trim();
  else if (typed.forget && login.authenticator) change.forget_authenticator = true;
  return change;
}

/** A login whose seals no longer open is typed anew whole: its identifier is lost too, and a
 * kept key is replaced or forgotten. */
function retypedWhole(login: VaultLogin, change: VaultLoginReplace): boolean {
  const keySettled =
    !login.authenticator ||
    change.authenticator_key !== undefined ||
    change.forget_authenticator === true;
  return change.username !== undefined && change.password !== undefined && keySettled;
}

/** Forget the kept key, offered only when one is kept and no new one is typed. */
function ForgetKey({
  lng,
  checked,
  onChange,
}: {
  lng: Language;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const { t } = useTranslation(lng);
  const id = useId();
  return (
    <div className="flex items-center gap-2 sm:col-span-2">
      <Checkbox id={id} checked={checked} onChange={event => onChange(event.target.checked)} />
      <Label htmlFor={id} className="text-sm font-normal">
        {t(`${SECTION}.forget_authenticator`)}
      </Label>
    </div>
  );
}

function ReplaceForm({
  lng,
  login,
  state,
  onClose,
}: {
  lng: Language;
  login: VaultLogin;
  state: VaultState;
  onClose: () => void;
}) {
  const { t } = useTranslation(lng);
  const [username, setUsername] = useState(login.username ?? '');
  const [password, setPassword] = useState('');
  const [key, setKey] = useState('');
  const [forget, setForget] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  // This form's own act: only its button spins; another act on its way makes it refuse.
  const [pending, setPending] = useState(false);
  const change = changeOf(login, { username, password, key, forget });
  const changed =
    Object.keys(change).length > 0 && (login.readable || retypedWhole(login, change));

  const save = async () => {
    setPending(true);
    const result = await state.replace(login.id, change);
    setPending(false);
    if (result.done) onClose();
    else setRefusal(refusalOf(result.error));
  };

  return (
    <form
      className="grid w-full gap-3 sm:grid-cols-2 sm:items-end"
      aria-label={t(`${SECTION}.replace_named`, { site: login.site })}
      onSubmit={event => {
        event.preventDefault();
        if (changed && !state.acting) void save();
      }}
    >
      <Input
        label={t(`${SECTION}.username_label`)}
        value={username}
        autoComplete="off"
        {...VERBATIM}
        onChange={event => setUsername(event.target.value)}
      />
      <Input
        type="password"
        label={t(`${SECTION}.new_password_label`)}
        placeholder={t(`${SECTION}.new_password_placeholder`)}
        value={password}
        autoComplete="new-password"
        {...VERBATIM}
        onChange={event => setPassword(event.target.value)}
      />
      <Input
        type="password"
        label={t(`${SECTION}.new_authenticator_label`)}
        placeholder={
          login.authenticator ? t(`${SECTION}.new_authenticator_placeholder`) : undefined
        }
        value={key}
        autoComplete="off"
        {...VERBATIM}
        onChange={event => {
          setKey(event.target.value);
          if (event.target.value.trim()) setForget(false);
        }}
      />
      {login.authenticator && !key.trim() && (
        <ForgetKey lng={lng} checked={forget} onChange={setForget} />
      )}
      <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
        <Button
          type="submit"
          size="sm"
          isLoading={pending}
          aria-disabled={!changed || state.acting || undefined}
        >
          {t(`${SECTION}.save`)}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>
          {t('common.cancel')}
        </Button>
      </div>
      {refusal && (
        <p role="alert" className="text-xs text-destructive sm:col-span-2">
          {t(`${SECTION}.errors.${refusal}`)}
        </p>
      )}
    </form>
  );
}

function LoginFacts({ lng, login }: { lng: Language; login: VaultLogin }) {
  const { t } = useTranslation(lng);
  // `flex-1`: a long line shrinks the facts, never sends the row's actions below them.
  return (
    <div className="min-w-0 flex-1 space-y-0.5">
      <p className="break-words text-sm font-medium text-foreground">{login.site}</p>
      {login.readable ? (
        <p className="break-words text-sm text-foreground">{login.username}</p>
      ) : (
        <p className="flex items-start gap-1.5 text-sm text-warning">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{t(`${SECTION}.unreadable`)}</span>
        </p>
      )}
      {login.authenticator && (
        <p className="text-xs text-muted-foreground">{t(`${SECTION}.authenticator_kept`)}</p>
      )}
      <p className="text-xs text-muted-foreground">
        {t(`${SECTION}.changed_on`, {
          date: formatDate(login.updated_at, lng, { dateStyle: 'medium' }),
        })}
      </p>
    </div>
  );
}

function LoginRow({
  lng,
  login,
  state,
  enabled,
}: {
  lng: Language;
  login: VaultLogin;
  state: VaultState;
  enabled: boolean;
}) {
  const { t } = useTranslation(lng);
  const [replacing, setReplacing] = useState(false);
  const [failed, setFailed] = useState(false);
  const replace = {
    key: 'replace',
    label: t(`${SECTION}.replace_named`, { site: login.site }),
    menuText: t(`${SECTION}.replace`),
    icon: Pencil,
    onSelect: () => setReplacing(true),
  };
  const remove = {
    key: 'delete',
    label: t(`${SECTION}.delete_named`, { site: login.site }),
    menuText: t(`${SECTION}.delete`),
    icon: Trash2,
    tone: 'destructive' as const,
    onSelect: () => {
      if (state.acting) return;
      void state.remove(login.id).then(result => setFailed(!result.done));
    },
  };
  return (
    <li className="flex flex-wrap items-start justify-between gap-3 py-3">
      <LoginFacts lng={lng} login={login} />
      <RowActions
        menuLabel={t(`${SECTION}.row_menu`, { site: login.site })}
        actions={enabled ? [replace, remove] : [remove]}
      />
      {failed && (
        <p role="alert" className="w-full text-xs text-destructive">
          {t(`${SECTION}.errors.delete`)}
        </p>
      )}
      {replacing && enabled && (
        <ReplaceForm lng={lng} login={login} state={state} onClose={() => setReplacing(false)} />
      )}
    </li>
  );
}

function KeepForm({ lng, state }: { lng: Language; state: VaultState }) {
  const { t } = useTranslation(lng);
  const [site, setSite] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [key, setKey] = useState('');
  const [refusal, setRefusal] = useState<string | null>(null);
  // This form's own act: only its button spins; another act on its way makes it refuse.
  const [pending, setPending] = useState(false);
  const typed = site.trim().length > 0 && username.trim().length > 0 && password.length > 0;
  const hintId = useId();

  const keep = async () => {
    setPending(true);
    const login: VaultLoginKeep = { site: site.trim(), username: username.trim(), password };
    if (key.trim()) login.authenticator_key = key.trim();
    const result = await state.keep(login);
    setPending(false);
    if (!result.done) {
      setRefusal(refusalOf(result.error));
      return;
    }
    setRefusal(null);
    setSite('');
    setUsername('');
    setPassword('');
    setKey('');
  };

  return (
    <form
      className="grid gap-3 sm:grid-cols-2 sm:items-end"
      aria-label={t(`${SECTION}.add_title`)}
      onSubmit={event => {
        event.preventDefault();
        if (typed && !state.acting) void keep();
      }}
    >
      <Input
        label={t(`${SECTION}.site_label`)}
        placeholder={t(`${SECTION}.site_placeholder`)}
        value={site}
        inputMode="url"
        autoComplete="off"
        {...VERBATIM}
        onChange={event => setSite(event.target.value)}
      />
      <Input
        label={t(`${SECTION}.username_label`)}
        placeholder={t(`${SECTION}.username_placeholder`)}
        value={username}
        autoComplete="off"
        {...VERBATIM}
        onChange={event => setUsername(event.target.value)}
      />
      <Input
        type="password"
        label={t(`${SECTION}.password_label`)}
        value={password}
        autoComplete="new-password"
        {...VERBATIM}
        onChange={event => setPassword(event.target.value)}
      />
      <Input
        type="password"
        label={t(`${SECTION}.authenticator_label`)}
        value={key}
        autoComplete="off"
        aria-describedby={hintId}
        {...VERBATIM}
        onChange={event => setKey(event.target.value)}
      />
      <p id={hintId} className="text-xs text-muted-foreground sm:col-span-2">
        {t(`${SECTION}.authenticator_hint`)}
      </p>
      <div className="sm:col-span-2">
        <Button
          type="submit"
          size="sm"
          isLoading={pending}
          aria-disabled={!typed || state.acting || undefined}
        >
          {t(`${SECTION}.add`)}
        </Button>
      </div>
      {refusal && (
        <p role="alert" className="text-xs text-destructive sm:col-span-2">
          {t(`${SECTION}.errors.${refusal}`)}
        </p>
      )}
    </form>
  );
}

function VaultBody({ lng, page, state }: { lng: Language; page: VaultPage; state: VaultState }) {
  const { t } = useTranslation(lng);
  const full = page.total >= page.max_logins;
  return (
    <div className="space-y-5" aria-busy={state.refreshing || undefined}>
      {!page.enabled && <p className="text-sm text-muted-foreground">{t(`${SECTION}.disabled`)}</p>}
      {page.total === 0 ? (
        <p className="text-sm text-muted-foreground">{t(`${SECTION}.empty`)}</p>
      ) : (
        <ul className="divide-y divide-border" aria-label={t(`${SECTION}.list_label`)}>
          {page.logins.map(login => (
            <LoginRow
              key={login.id}
              lng={lng}
              login={login}
              state={state}
              enabled={page.enabled}
            />
          ))}
        </ul>
      )}
      {page.enabled && (
        <div className="space-y-2">
          <p className="text-sm font-medium text-foreground">{t(`${SECTION}.add_title`)}</p>
          {full ? (
            <p className="text-sm text-muted-foreground">
              {t(`${SECTION}.full`, { max: page.max_logins })}
            </p>
          ) : (
            <KeepForm lng={lng} state={state} />
          )}
        </div>
      )}
    </div>
  );
}

export function VaultSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const state = useVault();
  let body;
  if (state.page) {
    body = <VaultBody lng={lng} page={state.page} state={state} />;
  } else if (state.error) {
    body = (
      <div className="flex items-center gap-3">
        <p className="text-sm text-muted-foreground">{t('common.error')}</p>
        <RetryButton type="button" size="sm" busy={state.loading} onRetry={() => void state.retry()}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  } else {
    body = <Skeleton className="h-32 w-full" label={t(`${SECTION}.loading`)} />;
  }
  return (
    <SettingsSection
      value="vault"
      title={t('settings.vault.title')}
      description={t('settings.vault.description')}
      icon={KeyRound}
    >
      {body}
    </SettingsSection>
  );
}
