/**
 * SkillKeysPanel — the keys a person keeps for a skill or a plugin (ADR-327
 * amendment 2026-12-04).
 *
 * What the screen owes the person who is about to paste a secret:
 *
 * - the list says WHERE each key goes and never shows one;
 * - a request leaves only for a key the person can see is complete, carries
 *   what they typed without the blanks around it, and a refusal of the server
 *   is said under the field it names;
 * - replacing a key starts from where it goes, never from its value, in place
 *   of its row, and the keyboard follows the press into the form and back;
 * - an instance that keeps no key shows no place to type one — and still lists
 *   and deletes a key kept before (ADR-280: the capability goes, never the
 *   record); one whose commands cannot reach the network says a key would not
 *   be used.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import type { UseSkillKeysReturn } from '@/hooks/useSkillKeys';
import type { SkillKey, SkillKeysListing } from '@/lib/skill-keys';

const { useSkillKeys } = vi.hoisted(() => ({ useSkillKeys: vi.fn() }));
vi.mock('@/hooks/useSkillKeys', () => ({ useSkillKeys }));
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));

import { SkillKeysPanel } from '../SkillKeysPanel';

const KEYS = 'settings.skills.keys';
const SECRET = 'sk-live-0123456789abcdef'; // gitleaks:allow

/** Echoes the key, with the name a row's action is about: two rows, two names. */
const t = (key: string, options?: Record<string, unknown>): string =>
  typeof options?.name === 'string' ? `${key}:${options.name}` : key;

function stored(over: Partial<SkillKey> = {}): SkillKey {
  return {
    name: 'NOTION_API_KEY',
    host: 'api.notion.com',
    header_name: 'Authorization',
    value_hint: 'cdef',
    updated_at: '2026-12-04T09:00:00Z',
    ...over,
  };
}

function listing(over: Partial<SkillKeysListing> = {}): SkillKeysListing {
  return {
    keys: [],
    max_keys: 3,
    name_max_chars: 64,
    value_min_chars: 8,
    value_max_chars: 4096,
    default_header: 'Authorization',
    network_available: true,
    ...over,
  };
}

function hook(over: Partial<UseSkillKeysReturn> = {}): UseSkillKeysReturn {
  return {
    listing: listing(),
    loading: false,
    refreshing: false,
    loadError: false,
    saving: false,
    refetch: vi.fn(),
    save: vi.fn().mockResolvedValue({ ok: true }),
    remove: vi.fn().mockResolvedValue(true),
    ...over,
  };
}

function panel(
  state: UseSkillKeysReturn,
  { standalone = false, offered = true }: { standalone?: boolean; offered?: boolean } = {}
) {
  useSkillKeys.mockReturnValue(state);
  return renderWithProviders(
    <SkillKeysPanel
      scope={{ kind: 'skill', id: 's-1' }}
      t={t}
      offered={offered}
      standalone={standalone}
    />
  );
}

async function fill(user: ReturnType<typeof panel>['user'], fields: Record<string, string>) {
  for (const [label, value] of Object.entries(fields)) {
    const field = screen.getByLabelText(`${KEYS}.${label}_label`);
    await user.clear(field);
    if (value) await user.type(field, value);
  }
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('what the list shows', () => {
  it('says where each key goes, and never shows one', () => {
    panel(
      hook({
        listing: listing({ keys: [stored(), stored({ name: 'OTHER_KEY', value_hint: '' })] }),
      })
    );

    expect(screen.getByText('NOTION_API_KEY')).toBeInTheDocument();
    expect(screen.getAllByText(`${KEYS}.row_where`)).toHaveLength(2);
    // The last characters tell two keys apart — only where the server gave some.
    expect(screen.getAllByText(`${KEYS}.row_hint`)).toHaveLength(1);
    expect(document.body.textContent).not.toContain(SECRET);
    expect(screen.queryByText(`${KEYS}.empty`)).toBeNull();
  });

  it('asks for the keys of ITS scope', () => {
    panel(hook());
    expect(useSkillKeys).toHaveBeenCalledWith({ kind: 'skill', id: 's-1' });
  });

  it('shows no place to type a key on an instance that keeps none', () => {
    const { container } = panel(hook({ listing: listing({ max_keys: 0 }) }));
    expect(container).toBeEmptyDOMElement();
  });

  it('says so where it is the whole content of its dialog, which would otherwise open empty', () => {
    panel(hook({ listing: listing({ max_keys: 0 }) }), { standalone: true });

    expect(screen.getByText(`${KEYS}.errors.not_kept_here`)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: `${KEYS}.add` })).toBeNull();
    // The dialog names it: no second title.
    expect(screen.queryByText(`${KEYS}.title`)).toBeNull();
  });

  it.each([
    ['stopped keeping any', { max_keys: 0 }, true],
    ['switched the skills off', { max_keys: 3 }, false],
  ])('still lists and deletes a key kept before the instance %s', async (_why, bounds, offered) => {
    const state = hook({ listing: listing({ ...bounds, keys: [stored()] }) });
    const { user } = panel(state, { offered });

    expect(screen.getByText('NOTION_API_KEY')).toBeInTheDocument();
    expect(screen.getByText(`${KEYS}.errors.not_kept_here`)).toBeInTheDocument();
    // Nothing is typed: neither a new key nor another value for this one.
    expect(screen.queryByRole('button', { name: `${KEYS}.add` })).toBeNull();
    expect(
      screen.queryByRole('button', { name: `${KEYS}.replace_aria:NOTION_API_KEY` })
    ).toBeNull();
    await user.click(screen.getByRole('button', { name: `${KEYS}.delete_aria:NOTION_API_KEY` }));
    expect(state.remove).toHaveBeenCalledWith('NOTION_API_KEY');
  });

  it('says a key would not be used while commands cannot reach the network', () => {
    panel(hook({ listing: listing({ network_available: false }) }));
    expect(screen.getByText(`${KEYS}.network_off`)).toBeInTheDocument();
  });

  it('offers to read again when the keys could not be read', async () => {
    const state = hook({ listing: null, loadError: true });
    const { user } = panel(state);

    expect(screen.getByText(`${KEYS}.errors.load_failed`)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(state.refetch).toHaveBeenCalledTimes(1);
    // Nothing to add to a list nobody could read.
    expect(screen.queryByRole('button', { name: `${KEYS}.add` })).toBeNull();
  });
});

describe('keeping a key', () => {
  it('sends what was typed, without the blanks around it, then closes the form', async () => {
    const state = hook();
    const { user } = panel(state);

    await user.click(screen.getByRole('button', { name: `${KEYS}.add` }));
    await fill(user, { name: 'NOTION_API_KEY', value: ` ${SECRET} `, host: ' api.notion.com ' });
    await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));

    await waitFor(() => expect(state.save).toHaveBeenCalledTimes(1));
    expect(state.save).toHaveBeenCalledWith('NOTION_API_KEY', {
      value: SECRET,
      host: 'api.notion.com',
      header_name: 'Authorization',
    });
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith(`${KEYS}.saved`));
    // The form is gone, and « Add a key » stands where it was, holding the keyboard.
    expect(screen.queryByLabelText(`${KEYS}.value_label`)).toBeNull();
    expect(screen.getByRole('button', { name: `${KEYS}.add` })).toHaveFocus();
  });

  it('takes the keyboard where it opens, on the form and never on a field', async () => {
    const { user } = panel(hook());

    await user.click(screen.getByRole('button', { name: `${KEYS}.add` }));

    // A field focused unasked raises a phone's keyboard before the person chose where to type.
    expect(screen.getByRole('form', { name: `${KEYS}.add` })).toHaveFocus();
    await user.click(screen.getByRole('button', { name: 'common.cancel' }));
    expect(screen.getByRole('button', { name: `${KEYS}.add` })).toHaveFocus();
  });

  it('says, before the save, that a name typed again replaces the key that holds it', async () => {
    const state = hook({ listing: listing({ keys: [stored()] }) });
    const { user } = panel(state);

    await user.click(screen.getByRole('button', { name: `${KEYS}.add` }));
    expect(screen.queryByText(`${KEYS}.replaces_notice`)).toBeNull();
    await fill(user, { name: 'NOTION_API_KEY' });

    expect(screen.getByText(`${KEYS}.replaces_notice`)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: `${KEYS}.replace` })).toBeInTheDocument();
  });

  it('asks nothing of the server for a key a person can see is incomplete', async () => {
    const state = hook();
    const { user } = panel(state);

    await user.click(screen.getByRole('button', { name: `${KEYS}.add` }));
    await fill(user, { name: 'NOTION_API_KEY', value: 'short', host: 'api.notion.com' });
    await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));

    expect(await screen.findByText(`${KEYS}.errors.value_too_short`)).toBeInTheDocument();
    expect(screen.getByLabelText(`${KEYS}.value_label`)).toBeInvalid();
    expect(state.save).not.toHaveBeenCalled();
  });

  it('says a refusal of the server under the field it names, the form kept', async () => {
    const state = hook({
      save: vi
        .fn()
        .mockResolvedValue({ ok: false, refusal: { field: 'name', reason: 'reserved' } }),
    });
    const { user } = panel(state);

    await user.click(screen.getByRole('button', { name: `${KEYS}.add` }));
    await fill(user, { name: 'HTTPS_PROXY', value: SECRET, host: 'api.notion.com' });
    await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));

    expect(await screen.findByText(`${KEYS}.errors.name_reserved`)).toBeInTheDocument();
    expect(screen.getByLabelText(`${KEYS}.name_label`)).toBeInvalid();
    // What was typed is still there to correct; correcting the field clears its error.
    expect(screen.getByLabelText(`${KEYS}.host_label`)).toHaveValue('api.notion.com');
    await user.type(screen.getByLabelText(`${KEYS}.name_label`), '_2');
    expect(screen.queryByText(`${KEYS}.errors.name_reserved`)).toBeNull();
    expect(toast.success).not.toHaveBeenCalled();
  });

  it.each([
    [{ limit: 3 }, `${KEYS}.errors.limit`],
    [{ disabled: true as const }, `${KEYS}.errors.not_kept_here`],
    [null, `${KEYS}.errors.save_failed`],
  ])('says a refusal that names no field in a toast', async (refusal, sentence) => {
    const state = hook({ save: vi.fn().mockResolvedValue({ ok: false, refusal }) });
    const { user } = panel(state);

    await user.click(screen.getByRole('button', { name: `${KEYS}.add` }));
    await fill(user, { name: 'A_KEY', value: SECRET, host: 'api.notion.com' });
    await user.click(screen.getByRole('button', { name: `${KEYS}.save` }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(sentence));
    expect(screen.getByLabelText(`${KEYS}.value_label`)).toBeInTheDocument();
  });

  it('refuses one more name at the cap, and says why', async () => {
    const state = hook({
      listing: listing({ max_keys: 1, keys: [stored()] }),
    });
    const { user } = panel(state);

    const add = screen.getByRole('button', { name: `${KEYS}.add` });
    expect(add).toHaveAttribute('aria-disabled', 'true');
    await user.click(add);
    expect(screen.queryByLabelText(`${KEYS}.name_label`)).toBeNull();
    expect(screen.getByText(`${KEYS}.limit_reached`)).toBeInTheDocument();
  });
});

describe('changing a key already kept', () => {
  it('starts a replacement from where the key goes, never from its value', async () => {
    const state = hook({
      listing: listing({ max_keys: 1, keys: [stored({ header_name: 'X-Api-Key' })] }),
    });
    const { user } = panel(state);

    await user.click(screen.getByRole('button', { name: `${KEYS}.replace_aria:NOTION_API_KEY` }));

    // The form stands where the row stood, and holds the keyboard the row's button held.
    const form = screen.getByRole('form', { name: `${KEYS}.replace_aria:NOTION_API_KEY` });
    expect(form).toHaveFocus();
    expect(screen.queryByText(`${KEYS}.row_where`)).toBeNull();
    // The name heads the form and is no field of it — replacing is not renaming.
    expect(form).toHaveTextContent('NOTION_API_KEY');
    expect(screen.queryByLabelText(`${KEYS}.name_label`)).toBeNull();
    expect(screen.getByLabelText(`${KEYS}.host_label`)).toHaveValue('api.notion.com');
    expect(screen.getByLabelText(`${KEYS}.header_label`)).toHaveValue('X-Api-Key');
    expect(screen.getByLabelText(`${KEYS}.value_label`)).toHaveValue('');
    // At the cap too: a kept key is replaced, and the button says so.
    expect(screen.getByRole('button', { name: `${KEYS}.replace` })).toBeInTheDocument();

    await user.type(screen.getByLabelText(`${KEYS}.value_label`), SECRET);
    await user.click(screen.getByRole('button', { name: `${KEYS}.replace` }));

    await waitFor(() =>
      expect(state.save).toHaveBeenCalledWith('NOTION_API_KEY', {
        value: SECRET,
        host: 'api.notion.com',
        header_name: 'X-Api-Key',
      })
    );
    // The row is drawn back in place of its form, and takes the keyboard on its first control.
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: `${KEYS}.replace_aria:NOTION_API_KEY` })
      ).toHaveFocus()
    );
  });

  it('keeps one form on screen: opening another closes the first without a word', async () => {
    const state = hook({
      listing: listing({ keys: [stored(), stored({ name: 'OTHER_KEY' })] }),
    });
    const { user } = panel(state);

    await user.click(screen.getByRole('button', { name: `${KEYS}.replace_aria:NOTION_API_KEY` }));
    await user.click(screen.getByRole('button', { name: `${KEYS}.replace_aria:OTHER_KEY` }));

    expect(screen.getAllByRole('form')).toHaveLength(1);
    expect(screen.getByRole('form', { name: `${KEYS}.replace_aria:OTHER_KEY` })).toHaveFocus();
    // The first row is back, and did not take the keyboard from the form that was asked for.
    expect(
      screen.getByRole('button', { name: `${KEYS}.replace_aria:NOTION_API_KEY` })
    ).toBeInTheDocument();
    expect(state.save).not.toHaveBeenCalled();
  });

  it('forgets a key, and says when it could not', async () => {
    const state = hook({
      listing: listing({ keys: [stored()] }),
      remove: vi.fn().mockResolvedValue(false),
    });
    const { user } = panel(state);

    await user.click(screen.getByRole('button', { name: `${KEYS}.delete_aria:NOTION_API_KEY` }));

    expect(state.remove).toHaveBeenCalledWith('NOTION_API_KEY');
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(`${KEYS}.errors.delete_failed`));
  });
});
