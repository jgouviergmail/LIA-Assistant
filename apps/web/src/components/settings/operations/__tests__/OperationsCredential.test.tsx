/**
 * The Claude CLI's credential on the Operations screen (ADR-408).
 *
 * What the panel owes an administrator: the state of the credential in words —
 * where it comes from, of which kind, since when — and never its value; a form
 * that says what is wrong with a typed value before the server is asked, and
 * forgets what was typed once it is done; a removal that is confirmed first.
 */
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import type { SetCredentialResult } from '@/hooks/useAdminOperations';
import type { CredentialRule, CredentialState } from '@/lib/operations';

import de from '../../../../../locales/de/translation.json';
import en from '../../../../../locales/en/translation.json';
import es from '../../../../../locales/es/translation.json';
import fr from '../../../../../locales/fr/translation.json';
import it_ from '../../../../../locales/it/translation.json';
import zh from '../../../../../locales/zh/translation.json';

const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

const confirm = vi.fn<(options: { title: string }) => Promise<boolean>>();
vi.mock('@/components/ui/use-confirm', () => ({
  useConfirm: () => ({ confirm, confirmDialog: null }),
}));

const setCredential = vi.fn<(kind: string, value: string) => Promise<SetCredentialResult>>();
const clearCredential = vi.fn<() => Promise<boolean>>();
vi.mock('@/hooks/useAdminOperations', () => ({
  useOperationsActs: () => ({ setCredential, clearCredential }),
}));

import { OperationsCredential } from '@/components/settings/operations/OperationsCredential';

const KEYS = 'settings.admin.operations.credential';
const RULE: CredentialRule = { min_chars: 16, max_chars: 4096, pattern: '[A-Za-z0-9._~+/=-]+' };
const SECRET = `sk-ant-oat01-${'S'.repeat(40)}`;

const t = (key: string, options?: Record<string, unknown>) =>
  options && 'date' in options ? `${key}#${String(options.date)}` : key;

function state(over: Partial<CredentialState> = {}): CredentialState {
  return {
    configured: true,
    kind: 'oauth_token',
    source: 'database',
    usable: true,
    updated_at: '2026-12-08T06:30:00Z',
    ...over,
  };
}

function show(credential: CredentialState, onChanged = vi.fn()) {
  render(
    <OperationsCredential
      credential={credential}
      rule={RULE}
      t={t}
      lng="en"
      readerZone="Asia/Tokyo"
      onChanged={onChanged}
    />
  );
  return onChanged;
}

describe('OperationsCredential', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    confirm.mockResolvedValue(true);
    setCredential.mockResolvedValue('saved');
    clearCredential.mockResolvedValue(true);
  });

  it('says where the credential comes from, its kind and since when — in the reader zone', () => {
    show(state());

    expect(screen.getByText(`${KEYS}.state.database`)).toBeVisible();
    expect(screen.getByText(`${KEYS}.kind.oauth_token`)).toBeVisible();
    // 06:30 UTC is 3:30 PM in Tokyo — the reader's zone, never the browser's.
    expect(screen.getByText(new RegExp(`${KEYS}\\.updated#.*3:30.PM`))).toBeVisible();
    expect(screen.getByRole('button', { name: `${KEYS}.replace` })).toBeVisible();
    expect(screen.getByRole('button', { name: `${KEYS}.remove` })).toBeVisible();
  });

  it('offers no removal of what the deployment environment holds', () => {
    show(state({ source: 'environment', updated_at: null }));

    expect(screen.getByText(`${KEYS}.state.environment`)).toBeVisible();
    expect(screen.queryByRole('button', { name: `${KEYS}.remove` })).toBeNull();
    expect(screen.getByRole('button', { name: `${KEYS}.replace` })).toBeVisible();
  });

  it('says that no task can run while none is set', () => {
    show(state({ configured: false, kind: null, source: null, usable: false, updated_at: null }));

    expect(screen.getByText(`${KEYS}.state.none`)).toBeVisible();
    expect(screen.getByText(`${KEYS}.none_hint`)).toBeVisible();
    expect(screen.getByRole('button', { name: `${KEYS}.set` })).toBeVisible();
  });

  it('warns about a credential a host cannot carry', () => {
    show(state({ usable: false }));

    expect(screen.getByText(`${KEYS}.unusable`)).toBeVisible();
  });

  it('says what is wrong with a typed value without asking the server', async () => {
    const user = userEvent.setup();
    show(state());
    await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));

    await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));
    expect(screen.getByText(`${KEYS}.errors.empty`)).toBeVisible();

    await user.type(screen.getByLabelText(`${KEYS}.value_label`), 'with a space 0123456789');
    await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));
    expect(screen.getByText(`${KEYS}.errors.characters`)).toBeVisible();
    expect(setCredential).not.toHaveBeenCalled();
  });

  it('says where a subscription token comes from, and links to the official page in a new tab', async () => {
    const user = userEvent.setup();
    show(state({ configured: false, kind: null, source: null, updated_at: null }));
    await user.click(screen.getByRole('button', { name: `${KEYS}.set` }));

    const link = screen.getByRole('link', { name: `${KEYS}.doc.oauth_token` });
    expect(link).toHaveAttribute('href', `${KEYS}.doc_url.oauth_token`);
    expect(link).toHaveAttribute('target', '_blank');
    expect(link.getAttribute('rel')?.split(' ')).toEqual(
      expect.arrayContaining(['noopener', 'noreferrer'])
    );
    // What to do with it is read with the field, not merely seen beside it.
    expect(screen.getByLabelText(`${KEYS}.value_label`)).toHaveAccessibleDescription(
      expect.stringContaining(`${KEYS}.how.oauth_token`)
    );
  });

  it('follows the chosen kind: an API key is pointed to its own page', async () => {
    const user = userEvent.setup();
    show(state());
    await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));

    await user.selectOptions(screen.getByLabelText(`${KEYS}.kind_label`), 'api_key');

    expect(screen.getByRole('link', { name: `${KEYS}.doc.api_key` })).toHaveAttribute(
      'href',
      `${KEYS}.doc_url.api_key`
    );
    expect(screen.queryByRole('link', { name: `${KEYS}.doc.oauth_token` })).toBeNull();
    expect(screen.getByLabelText(`${KEYS}.value_label`)).toHaveAccessibleDescription(
      expect.stringContaining(`${KEYS}.how.api_key`)
    );
  });

  it('saves a valid credential of the chosen kind, then forgets what was typed', async () => {
    const user = userEvent.setup();
    const onChanged = show(state());
    await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));
    await user.selectOptions(screen.getByLabelText(`${KEYS}.kind_label`), 'api_key');
    const field = screen.getByLabelText(`${KEYS}.value_label`);
    expect(field).toHaveAttribute('type', 'password');
    await user.type(field, SECRET);

    await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));

    expect(setCredential).toHaveBeenCalledWith('api_key', SECRET);
    expect(toast.success).toHaveBeenCalledWith(`${KEYS}.saved`);
    expect(onChanged).toHaveBeenCalledTimes(1);
    // The form is gone, and with it the value: opening it again shows an empty field.
    expect(screen.queryByLabelText(`${KEYS}.value_label`)).toBeNull();
    await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));
    expect(screen.getByLabelText(`${KEYS}.value_label`)).toHaveValue('');
  });

  it('keeps the form open on a refusal, and says it under the field', async () => {
    const user = userEvent.setup();
    setCredential.mockResolvedValue('refused');
    const onChanged = show(state());
    await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));
    await user.type(screen.getByLabelText(`${KEYS}.value_label`), SECRET);

    await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));

    expect(screen.getByText(`${KEYS}.errors.refused`)).toBeVisible();
    expect(screen.getByLabelText(`${KEYS}.value_label`)).toHaveValue(SECRET);
    expect(onChanged).not.toHaveBeenCalled();
  });

  it('says a save that failed, and keeps what was typed', async () => {
    const user = userEvent.setup();
    setCredential.mockResolvedValue('failed');
    show(state());
    await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));
    await user.type(screen.getByLabelText(`${KEYS}.value_label`), SECRET);

    await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));

    expect(toast.error).toHaveBeenCalledWith(`${KEYS}.errors.save_failed`);
    expect(screen.getByLabelText(`${KEYS}.value_label`)).toHaveValue(SECRET);
  });

  it('cancels without asking anything', async () => {
    const user = userEvent.setup();
    show(state());
    await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));
    await user.type(screen.getByLabelText(`${KEYS}.value_label`), SECRET);

    await user.click(screen.getByRole('button', { name: 'common.cancel' }));

    expect(screen.queryByLabelText(`${KEYS}.value_label`)).toBeNull();
    expect(setCredential).not.toHaveBeenCalled();
  });

  it('removes the credential only once confirmed', async () => {
    const user = userEvent.setup();
    confirm.mockResolvedValueOnce(false);
    const onChanged = show(state());

    await user.click(screen.getByRole('button', { name: `${KEYS}.remove` }));
    expect(clearCredential).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: `${KEYS}.remove` }));
    expect(confirm).toHaveBeenLastCalledWith(
      expect.objectContaining({ title: `${KEYS}.remove_title` })
    );
    expect(clearCredential).toHaveBeenCalledTimes(1);
    expect(toast.success).toHaveBeenCalledWith(`${KEYS}.removed`);
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it('says a removal that failed', async () => {
    const user = userEvent.setup();
    clearCredential.mockResolvedValue(false);
    const onChanged = show(state());

    await user.click(screen.getByRole('button', { name: `${KEYS}.remove` }));

    expect(toast.error).toHaveBeenCalledWith(`${KEYS}.errors.remove_failed`);
    expect(onChanged).not.toHaveBeenCalled();
  });

  /**
   * A control the person pressed and that leaves — the button that opens the
   * form, the form's own buttons, a Remove whose credential is gone — must not
   * drop the keyboard on the page: what is drawn in its place takes it.
   */
  describe('the keyboard', () => {
    let restore: () => void;

    beforeEach(() => {
      restore = emulateChromeBlur();
    });

    afterEach(() => {
      restore();
    });

    it('is not taken by a panel that is merely drawn', () => {
      show(state());

      expect(document.body).toHaveFocus();
    });

    it('goes into the form that replaces the button pressed', async () => {
      const user = userEvent.setup();
      show(state());

      await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));

      expect(screen.getByLabelText(`${KEYS}.kind_label`)).toHaveFocus();
    });

    it('returns to the button drawn in place of a cancelled form', async () => {
      const user = userEvent.setup();
      show(state());
      await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));

      await user.click(screen.getByRole('button', { name: 'common.cancel' }));

      expect(screen.getByRole('button', { name: `${KEYS}.replace` })).toHaveFocus();
    });

    it('returns to the button drawn in place of the form once a credential is saved', async () => {
      const user = userEvent.setup();
      show(state());
      await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));
      await user.type(screen.getByLabelText(`${KEYS}.value_label`), SECRET);

      await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));

      expect(toast.success).toHaveBeenCalledWith(`${KEYS}.saved`);
      expect(screen.getByRole('button', { name: `${KEYS}.replace` })).toHaveFocus();
    });

    it('goes to what remains once a removed credential takes its Remove away', async () => {
      const user = userEvent.setup();
      const panel = (credential: CredentialState) => (
        <OperationsCredential
          credential={credential}
          rule={RULE}
          t={t}
          lng="en"
          readerZone="Asia/Tokyo"
          onChanged={vi.fn()}
        />
      );
      const { rerender } = render(panel(state()));
      await user.click(screen.getByRole('button', { name: `${KEYS}.remove` }));
      expect(toast.success).toHaveBeenCalledWith(`${KEYS}.removed`);

      // Whoever holds the credential's state read it again: nothing is set here any more.
      rerender(
        panel(
          state({ configured: false, kind: null, source: null, usable: false, updated_at: null })
        )
      );
      await act(async () => {});

      expect(screen.queryByRole('button', { name: `${KEYS}.remove` })).toBeNull();
      expect(screen.getByRole('button', { name: `${KEYS}.set` })).toHaveFocus();
    });
  });

  describe("the vendor's pages", () => {
    // Each answered 200 in its language on 2026-12-08; the vendor spells Chinese zh-CN.
    it.each([
      ['en', en, 'en'],
      ['fr', fr, 'fr'],
      ['de', de, 'de'],
      ['es', es, 'es'],
      ['it', it_, 'it'],
      ['zh', zh, 'zh-CN'],
    ])('point a %s reader to the pages of their language', (_lng, locale, docs) => {
      expect(locale.settings.admin.operations.credential.doc_url).toEqual({
        oauth_token: `https://code.claude.com/docs/${docs}/authentication`,
        api_key: `https://platform.claude.com/docs/${docs}/get-api-key`,
      });
    });
  });
});
