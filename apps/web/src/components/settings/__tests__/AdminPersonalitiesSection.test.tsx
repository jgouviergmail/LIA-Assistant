/**
 * AdminPersonalitiesSection — the personality catalogue: loading, listing in
 * `sort_order`, the load failure, and the four row actions. Two invariants
 * carry real consequences and are pinned here: the **default personality can
 * never be deleted** (refused before any confirmation is even asked), and
 * promoting an already-default personality is a no-op. Delete and translate
 * surface the server's own message when it provides one.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import {
  answerConfirmDialog,
  fireEvent,
  renderWithProviders,
  screen,
  waitFor,
} from '@/__tests__/test-utils';
import type { PersonalityResponse } from '@/types/personality';

const {
  fetchPersonalitiesAdmin,
  createPersonality,
  updatePersonality,
  deletePersonality,
  translatePersonality,
} = vi.hoisted(() => ({
  fetchPersonalitiesAdmin: vi.fn(),
  createPersonality: vi.fn(),
  updatePersonality: vi.fn(),
  deletePersonality: vi.fn(),
  translatePersonality: vi.fn(),
}));
vi.mock('@/lib/api/personality', () => ({
  fetchPersonalitiesAdmin,
  createPersonality,
  updatePersonality,
  deletePersonality,
  translatePersonality,
}));
const { personalityStoreRefetch } = vi.hoisted(() => ({ personalityStoreRefetch: vi.fn() }));
vi.mock('@/stores/personalityStore', () => ({
  usePersonalityStore: { getState: () => ({ refetch: personalityStoreRefetch }) },
}));

const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/lib/logger', () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

import AdminPersonalitiesSection from '../AdminPersonalitiesSection';

const I18N = 'settings.admin.personalities';
const TIP = `${I18N}.tooltips`;

function personality(over: Partial<PersonalityResponse> = {}): PersonalityResponse {
  return {
    id: 'p1',
    code: 'coach',
    emoji: '🏅',
    is_default: false,
    is_active: true,
    sort_order: 0,
    prompt_instruction: 'Be encouraging.',
    translations: [],
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    ...over,
  };
}

function render() {
  return renderWithProviders(<AdminPersonalitiesSection lng="en" />);
}

async function renderLoaded(list: PersonalityResponse[] = [personality()]) {
  fetchPersonalitiesAdmin.mockResolvedValue(list);
  const utils = render();
  // The code is echoed in more than one place (responsive layouts) — match all.
  await screen.findAllByText('coach');
  return utils;
}

beforeEach(() => {
  vi.clearAllMocks();
  fetchPersonalitiesAdmin.mockResolvedValue([personality()]);
  createPersonality.mockResolvedValue(personality());
  updatePersonality.mockResolvedValue(personality());
  deletePersonality.mockResolvedValue(undefined);
  translatePersonality.mockResolvedValue(undefined);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('AdminPersonalitiesSection — listing', () => {
  it('lists personalities ordered by sort_order', async () => {
    await renderLoaded([
      personality({ id: 'p2', code: 'zen', sort_order: 2 }),
      personality({ id: 'p1', code: 'coach', sort_order: 1 }),
    ]);
    const codes = screen.getAllByText(/^(coach|zen)$/).map(n => n.textContent);
    // `coach` (sort_order 1) must appear before `zen` (sort_order 2).
    expect(codes.indexOf('coach')).toBeLessThan(codes.indexOf('zen'));
  });

  it('reports a load failure', async () => {
    fetchPersonalitiesAdmin.mockRejectedValue(new Error('500'));
    render();
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(`${I18N}.errors.loading`));
  });
});

describe('AdminPersonalitiesSection — protected default', () => {
  it('hides both destructive affordances on the default row', async () => {
    await renderLoaded([personality({ is_default: true })]);
    // The default personality can neither be deleted nor re-promoted: the UI
    // removes the affordances entirely (`handleDelete`'s `delete_default` guard
    // is defence in depth, unreachable from the interface).
    expect(screen.queryByRole('button', { name: `${TIP}.delete` })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: `${TIP}.set_default` })).not.toBeInTheDocument();
  });

  it('still offers them on a non-default row', async () => {
    await renderLoaded([personality({ is_default: false })]);
    expect(screen.getByRole('button', { name: `${TIP}.delete` })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: `${TIP}.set_default` })).toBeInTheDocument();
  });
});

describe('AdminPersonalitiesSection — row actions', () => {
  it('toggles activity through one named switch, including keyboard activation', async () => {
    const { user } = await renderLoaded();
    const toggle = screen.getByRole('switch', { name: `${TIP}.deactivate` });
    expect(toggle).toBeChecked();
    expect(toggle.closest('button')?.parentElement?.closest('button')).toBeNull();

    toggle.focus();
    await user.keyboard(' ');

    await waitFor(() => expect(updatePersonality).toHaveBeenCalledWith('p1', { is_active: false }));
    expect(toast.success).toHaveBeenCalledWith(`${I18N}.success.deactivated`);
  });

  it('deletes a non-default personality once confirmed and refreshes', async () => {
    // W4b: the destructive path now goes through the in-app dialog, so the
    // test presses the confirming button instead of stubbing window.confirm.
    const { user } = await renderLoaded();
    await user.click(screen.getByRole('button', { name: `${TIP}.delete` }));
    await answerConfirmDialog(user);
    await waitFor(() => expect(deletePersonality).toHaveBeenCalledWith('p1'));
    expect(toast.success).toHaveBeenCalledWith(`${I18N}.success.deleted`);
    // The list is re-read after the mutation (initial + refresh).
    await waitFor(() => expect(fetchPersonalitiesAdmin).toHaveBeenCalledTimes(2));
  });

  it('does not delete when the confirmation is dismissed', async () => {
    const { user } = await renderLoaded();
    await user.click(screen.getByRole('button', { name: `${TIP}.delete` }));
    await answerConfirmDialog(user, false);
    expect(deletePersonality).not.toHaveBeenCalled();
  });

  it('surfaces the server message when a delete is refused', async () => {
    deletePersonality.mockRejectedValue(new Error('personality is in use'));
    const { user } = await renderLoaded();
    await user.click(screen.getByRole('button', { name: `${TIP}.delete` }));
    await answerConfirmDialog(user);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('personality is in use'));
  });

  it('promotes a non-default personality to default', async () => {
    const { user } = await renderLoaded();
    await user.click(screen.getByRole('button', { name: `${TIP}.set_default` }));
    await waitFor(() => expect(updatePersonality).toHaveBeenCalledWith('p1', { is_default: true }));
    expect(toast.success).toHaveBeenCalledWith(`${I18N}.success.set_default`);
  });

  it('forgets an Edit that only opened the editor: a switch saved afterwards spins no Edit', async () => {
    let release: (value: PersonalityResponse) => void = () => {};
    const { user } = await renderLoaded();
    const edit = screen.getByRole('button', { name: `${TIP}.edit` });
    await user.click(edit);
    await user.click(screen.getByRole('button', { name: `${I18N}.dialog.cancel` }));
    updatePersonality.mockReturnValue(
      new Promise<PersonalityResponse>(resolve => {
        release = resolve;
      })
    );

    // The row's switch saves its change: the row's buttons refuse, the Edit is not on its way.
    await user.click(screen.getByRole('switch', { name: `${TIP}.deactivate` }));
    await waitFor(() => expect(updatePersonality).toHaveBeenCalledWith('p1', { is_active: false }));
    expect(edit).toHaveAttribute('aria-disabled', 'true');
    expect(edit).not.toHaveAttribute('aria-busy');

    release(personality({ is_active: false }));
    await waitFor(() => expect(edit).not.toHaveAttribute('aria-disabled'));
  });

  it('says the confirmed deletion is on its way on its Delete button until it ends', async () => {
    let release: (value: undefined) => void = () => {};
    deletePersonality.mockReturnValue(
      new Promise<undefined>(resolve => {
        release = resolve;
      })
    );
    const { user } = await renderLoaded();
    const remove = screen.getByRole('button', { name: `${TIP}.delete` });

    await user.click(remove);
    await answerConfirmDialog(user);

    await waitFor(() => expect(deletePersonality).toHaveBeenCalledWith('p1'));
    expect(remove).toHaveAttribute('aria-busy', 'true');
    expect(screen.getByRole('button', { name: `${TIP}.set_default` })).not.toHaveAttribute(
      'aria-busy'
    );
    release(undefined);
    await waitFor(() => expect(remove).not.toHaveAttribute('aria-busy'));
  });

  it('generates translations and surfaces the server message on failure', async () => {
    translatePersonality.mockRejectedValue(new Error('quota exceeded'));
    const { user } = await renderLoaded();
    await user.click(screen.getByRole('button', { name: `${TIP}.generate_translations` }));
    await waitFor(() => expect(translatePersonality).toHaveBeenCalledWith('p1'));
    expect(toast.error).toHaveBeenCalledWith('quota exceeded');
  });
});

describe('AdminPersonalitiesSection — saving from the dialog', () => {
  it('keeps the submit button focused and refuses a second save while one runs', async () => {
    let release: (value: PersonalityResponse) => void = () => {};
    createPersonality.mockReturnValue(
      new Promise<PersonalityResponse>(resolve => {
        release = resolve;
      })
    );
    const { user } = await renderLoaded();
    await user.click(screen.getByRole('button', { name: `${I18N}.new_personality` }));
    await user.type(screen.getByLabelText(`${I18N}.dialog.code_label`), 'mentor');
    await user.type(screen.getByLabelText(`${I18N}.dialog.emoji_label`), 'M');
    await user.type(screen.getByLabelText(`${I18N}.dialog.title_label`), 'Mentor');
    await user.type(screen.getByLabelText(`${I18N}.dialog.description_label`), 'Guides.');
    await user.type(screen.getByLabelText(`${I18N}.dialog.prompt_label`), 'Guide gently.');
    const submit = screen.getByRole('button', { name: `${I18N}.dialog.create` });
    await user.click(submit);

    // Busy, never `disabled`: a disabled control holding the focus throws it to <body>.
    await waitFor(() => expect(submit).toHaveAttribute('aria-busy', 'true'));
    expect(submit).toHaveAttribute('aria-disabled', 'true');
    expect(submit).not.toBeDisabled();
    expect(submit).toHaveFocus();
    await user.click(submit);
    // The busy button cancels its own click; a submit reaching the form otherwise is refused.
    const form = submit.closest('form');
    if (!form) throw new Error('the submit button sits in no form');
    fireEvent.submit(form);
    expect(createPersonality).toHaveBeenCalledTimes(1);

    release(personality({ code: 'mentor' }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith(`${I18N}.success.created`));
  });
});

describe('AdminPersonalitiesSection — read lifetime', () => {
  it('hands the list read a signal that unmounting aborts', async () => {
    fetchPersonalitiesAdmin.mockImplementation(() => new Promise(() => {}));
    const { unmount } = render();
    await waitFor(() => expect(fetchPersonalitiesAdmin).toHaveBeenCalledTimes(1));
    const [signal] = fetchPersonalitiesAdmin.mock.calls[0] as [AbortSignal];
    expect(signal.aborted).toBe(false);

    unmount();

    expect(signal.aborted).toBe(true);
  });

  it('keeps the newest re-read when an older one answers last', async () => {
    const { user } = await renderLoaded();
    const answers: ((list: PersonalityResponse[]) => void)[] = [];
    fetchPersonalitiesAdmin.mockImplementation(
      () => new Promise<PersonalityResponse[]>(resolve => answers.push(resolve))
    );
    const translate = screen.getByRole('button', { name: `${TIP}.generate_translations` });

    await user.click(translate);
    await waitFor(() => expect(answers).toHaveLength(1));
    const [older] = fetchPersonalitiesAdmin.mock.calls[1] as [AbortSignal];
    // A re-read is not a first load: the rows stay, the table says it is busy.
    expect(screen.getAllByText('coach')).not.toHaveLength(0);
    expect(screen.getByRole('table').parentElement).toHaveAttribute('aria-busy', 'true');
    // The action's transition ends with the translation; its re-read does not.
    await waitFor(() => expect(translate).toBeEnabled());
    await user.click(translate);
    await waitFor(() => expect(answers).toHaveLength(2));

    expect(older.aborted).toBe(true);
    answers[1]([personality({ code: 'fresh' })]);
    expect(await screen.findAllByText('fresh')).not.toHaveLength(0);
    answers[0]([personality({ code: 'stale' })]);
    await waitFor(() => expect(translatePersonality).toHaveBeenCalledTimes(2));
    expect(screen.queryByText('stale')).not.toBeInTheDocument();
    expect(screen.getAllByText('fresh')).not.toHaveLength(0);
  });
});

describe('AdminPersonalitiesSection — the styles offered to users', () => {
  it('refreshes the shared catalogue after a mutation, not only its own list', async () => {
    // The header selector and the settings panel read one shared store, which
    // caches for the session. Its own list being re-read is not enough: a
    // style created here would exist nowhere a user can pick it until a full
    // page reload — the very staleness the shared state was meant to end.
    const { user } = await renderLoaded();

    await user.click(screen.getByRole('button', { name: `${TIP}.delete` }));
    await answerConfirmDialog(user);

    await waitFor(() => expect(personalityStoreRefetch).toHaveBeenCalledTimes(1));
  });

  it('does not refresh it on mount, which would double every page load', async () => {
    await renderLoaded();

    expect(personalityStoreRefetch).not.toHaveBeenCalled();
  });
});
