/**
 * AdminSkillsSection — the admin skill catalogue: loading / empty / listing
 * (user-scoped skills must never leak in), the **file import** with its
 * server-detail error passthrough, the catalogue reload, the system-level
 * toggle, description translation, download, the confirm-gated deletion, and
 * the description editor (prefilled from the admin's own language).
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor, fireEvent } from '@/__tests__/test-utils';
import type { Skill, useSkills as useSkillsFn } from '@/hooks/useSkills';

const { useSkills } = vi.hoisted(() => ({ useSkills: vi.fn() }));
vi.mock('@/hooks/useSkills', () => ({ useSkills }));
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));

import { AdminSkillsSection } from '../AdminSkillsSection';

const I18N = 'settings.skills';
type SkillsHook = ReturnType<typeof useSkillsFn>;

function skill(over: Partial<Skill> = {}): Skill {
  return {
    name: 'invoice-parser',
    description: 'Parses invoices',
    descriptions: null,
    scope: 'admin',
    category: null,
    priority: 0,
    always_loaded: false,
    has_scripts: false,
    has_plan_template: false,
    enabled_for_user: true,
    admin_enabled: true,
    ...over,
  };
}

function hook(over: Partial<SkillsHook> = {}) {
  return {
    skills: [skill()],
    loading: false,
    refreshing: false,
    error: null,
    refetch: vi.fn(),
    reloadSkills: vi.fn().mockResolvedValue({ count: 3 }),
    reloading: false,
    importAdminSkill: vi.fn().mockResolvedValue({ name: 'imported-skill' }),
    deleteAdminSkill: vi.fn().mockResolvedValue(undefined),
    adminSystemToggleSkill: vi.fn().mockResolvedValue({ admin_enabled: false }),
    togglingSystem: false,
    translateSkillDescription: vi.fn().mockResolvedValue({ ok: true }),
    translating: false,
    updateAdminSkillDescription: vi.fn().mockResolvedValue({ ok: true }),
    updatingDescription: false,
    downloadSkill: vi.fn().mockResolvedValue(undefined),
    ...over,
  };
}

function render() {
  return renderWithProviders(<AdminSkillsSection lng="en" />);
}

/** The import control is a deliberately hidden native file input. */
function fileInput(container: HTMLElement): HTMLInputElement {
  const input = container.querySelector('input[type="file"]');
  if (!input) throw new Error('no file input rendered');
  return input as HTMLInputElement;
}

beforeEach(() => {
  vi.clearAllMocks();
  useSkills.mockReturnValue(hook());
});

describe('AdminSkillsSection — listing', () => {
  it('shows the empty state when no admin skill exists', () => {
    useSkills.mockReturnValue(hook({ skills: [] }));
    render();
    expect(screen.getByText(`${I18N}.empty`)).toBeInTheDocument();
  });

  it('never lists user-scoped skills in the admin catalogue', () => {
    useSkills.mockReturnValue(
      hook({ skills: [skill(), skill({ name: 'personal-note', scope: 'user' })] })
    );
    render();
    expect(screen.getByText('invoice-parser')).toBeInTheDocument();
    expect(screen.queryByText('personal-note')).not.toBeInTheDocument();
  });
});

describe('AdminSkillsSection — import', () => {
  it('imports the picked file and confirms with the created name', async () => {
    const importAdminSkill = vi.fn().mockResolvedValue({ name: 'imported-skill' });
    useSkills.mockReturnValue(hook({ importAdminSkill }));
    const { container } = render();
    const file = new File(['# skill'], 'skill.md', { type: 'text/markdown' });
    fireEvent.change(fileInput(container), { target: { files: [file] } });
    await waitFor(() => expect(importAdminSkill).toHaveBeenCalledWith(file));
    expect(toast.success).toHaveBeenCalledWith(`${I18N}.import_success`);
  });

  it('surfaces the server detail when the import is rejected', async () => {
    const importAdminSkill = vi.fn().mockRejectedValue(new Error('skill already exists'));
    useSkills.mockReturnValue(hook({ importAdminSkill }));
    const { container } = render();
    const file = new File(['# skill'], 'skill.md', { type: 'text/markdown' });
    fireEvent.change(fileInput(container), { target: { files: [file] } });
    // The API detail wins over the generic fallback.
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('skill already exists'));
  });

  it('ignores a cancelled file picker', async () => {
    const importAdminSkill = vi.fn();
    useSkills.mockReturnValue(hook({ importAdminSkill }));
    const { container } = render();
    fireEvent.change(fileInput(container), { target: { files: [] } });
    expect(importAdminSkill).not.toHaveBeenCalled();
  });
});

describe('AdminSkillsSection — catalogue actions', () => {
  it('reloads the catalogue and reports how many skills were found', async () => {
    const reloadSkills = vi.fn().mockResolvedValue({ count: 7 });
    useSkills.mockReturnValue(hook({ reloadSkills }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: `${I18N}.reload_button` }));
    await waitFor(() => expect(reloadSkills).toHaveBeenCalledTimes(1));
    expect(toast.success).toHaveBeenCalledWith(`${I18N}.reload_success`);
  });

  it('reports a failed reload', async () => {
    useSkills.mockReturnValue(hook({ reloadSkills: vi.fn().mockRejectedValue(new Error('x')) }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: `${I18N}.reload_button` }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(`${I18N}.reload_error`));
  });

  it('toggles a skill system-wide and words the toast from the server state', async () => {
    const adminSystemToggleSkill = vi.fn().mockResolvedValue({ admin_enabled: false });
    useSkills.mockReturnValue(hook({ adminSystemToggleSkill }));
    const { user } = render();
    await user.click(screen.getByRole('switch', { name: `${I18N}.toggle_skill` }));
    await waitFor(() => expect(adminSystemToggleSkill).toHaveBeenCalledWith('invoice-parser'));
    expect(toast.success).toHaveBeenCalledWith(`${I18N}.disabled_toast`);
  });

  it('translates a description', async () => {
    const translateSkillDescription = vi.fn().mockResolvedValue({ ok: true });
    useSkills.mockReturnValue(hook({ translateSkillDescription }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: `${I18N}.translate_button_label` }));
    await waitFor(() => expect(translateSkillDescription).toHaveBeenCalledWith('invoice-parser'));
    expect(toast.success).toHaveBeenCalledWith(`${I18N}.translate_success`);
  });

  it('downloads a skill bundle and reports a failure', async () => {
    const downloadSkill = vi.fn().mockRejectedValue(new Error('nope'));
    useSkills.mockReturnValue(hook({ downloadSkill }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: `${I18N}.download_button` }));
    await waitFor(() => expect(downloadSkill).toHaveBeenCalledWith('invoice-parser', true));
    expect(toast.error).toHaveBeenCalledWith(`${I18N}.download_error`);
  });
});

describe('AdminSkillsSection — destructive & editing', () => {
  it('deletes a skill only after the confirmation is validated', async () => {
    const deleteAdminSkill = vi.fn().mockResolvedValue(undefined);
    useSkills.mockReturnValue(hook({ deleteAdminSkill }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: `${I18N}.delete_admin_button` }));
    await screen.findByText(`${I18N}.delete_admin_confirm_title`);
    expect(deleteAdminSkill).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'common.delete' }));
    await waitFor(() => expect(deleteAdminSkill).toHaveBeenCalledWith('invoice-parser'));
    expect(toast.success).toHaveBeenCalledWith(`${I18N}.delete_admin_success`);
  });

  it('edits a description prefilled from the admin language and saves it', async () => {
    const updateAdminSkillDescription = vi.fn().mockResolvedValue({ ok: true });
    useSkills.mockReturnValue(
      hook({
        skills: [skill({ descriptions: { en: 'English text', fr: 'Texte FR' } })],
        updateAdminSkillDescription,
      })
    );
    const { user } = render();
    await user.click(screen.getByRole('button', { name: `${I18N}.edit_description_button` }));
    const textarea = await screen.findByPlaceholderText(`${I18N}.edit_description_label`);
    // Prefilled with the admin's own language, not the raw fallback.
    expect(textarea).toHaveValue('English text');
    await user.clear(textarea);
    await user.type(textarea, 'Reworded description');
    await user.click(screen.getByRole('button', { name: `${I18N}.edit_description_submit` }));
    await waitFor(() =>
      expect(updateAdminSkillDescription).toHaveBeenCalledWith(
        'invoice-parser',
        'Reworded description',
        'en'
      )
    );
  });

  it('refuses to save a description shorter than the 10-character minimum', async () => {
    const updateAdminSkillDescription = vi.fn();
    useSkills.mockReturnValue(hook({ updateAdminSkillDescription }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: `${I18N}.edit_description_button` }));
    const textarea = await screen.findByPlaceholderText(`${I18N}.edit_description_label`);
    await user.clear(textarea);
    await user.type(textarea, 'too short');
    expect(screen.getByRole('button', { name: `${I18N}.edit_description_submit` })).toBeDisabled();
    expect(updateAdminSkillDescription).not.toHaveBeenCalled();
  });
});

/**
 * A control busy with its own action stays focusable: `disabled` on the control holding the
 * focus throws a keyboard user back to <body>. Busy means `aria-disabled` + `aria-busy`, and a
 * second activation runs nothing.
 */
describe('AdminSkillsSection — busy, never disabled', () => {
  /** A call that answers only when the test releases it. */
  function deferred<T>() {
    let release: (value: T) => void = () => {};
    const promise = new Promise<T>(resolve => {
      release = resolve;
    });
    return { promise, release };
  }

  function expectBusyAndFocused(control: HTMLElement) {
    expect(control).toHaveAttribute('aria-busy', 'true');
    expect(control).toHaveAttribute('aria-disabled', 'true');
    expect(control).not.toBeDisabled();
    expect(control).toHaveFocus();
  }

  it('keeps the reload button focused and refuses a second reload while one runs', async () => {
    const reloadSkills = vi.fn().mockResolvedValue({ count: 3 });
    useSkills.mockReturnValue(hook({ reloadSkills }));
    const { user, rerender } = render();
    const reload = screen.getByRole('button', { name: `${I18N}.reload_button` });
    reload.focus();

    useSkills.mockReturnValue(hook({ reloadSkills, reloading: true }));
    rerender(<AdminSkillsSection lng="en" />);

    expectBusyAndFocused(reload);
    await user.click(reload);
    expect(reloadSkills).not.toHaveBeenCalled();
  });

  it('keeps the import button focused while the picked file imports', async () => {
    const answer = deferred<Awaited<ReturnType<SkillsHook['importAdminSkill']>>>();
    const importAdminSkill = vi.fn<SkillsHook['importAdminSkill']>(() => answer.promise);
    useSkills.mockReturnValue(hook({ importAdminSkill }));
    const { container, user } = render();
    const importButton = screen.getByRole('button', { name: `${I18N}.import_button` });
    const input = fileInput(container);
    const openPicker = vi.spyOn(input, 'click');
    // The file picker hands the focus back to the button that opened it.
    importButton.focus();
    const file = new File(['# skill'], 'skill.md', { type: 'text/markdown' });
    fireEvent.change(input, { target: { files: [file] } });

    await waitFor(() => expect(importButton).toHaveAttribute('aria-busy', 'true'));
    expectBusyAndFocused(importButton);
    await user.click(importButton);
    expect(openPicker).not.toHaveBeenCalled();

    answer.release(skill({ name: 'imported-skill' }));
    await waitFor(() => expect(importButton).not.toHaveAttribute('aria-busy'));
    expect(toast.success).toHaveBeenCalledWith(`${I18N}.import_success`);
  });

  it('marks the translating row busy, focused, while the other rows wait', async () => {
    const answer = deferred<Awaited<ReturnType<SkillsHook['translateSkillDescription']>>>();
    const translateSkillDescription = vi.fn<SkillsHook['translateSkillDescription']>(
      () => answer.promise
    );
    const skills = [skill(), skill({ name: 'mail-sorter' })];
    useSkills.mockReturnValue(hook({ skills, translateSkillDescription }));
    const { user, rerender } = render();
    const [asked, other] = screen.getAllByRole('button', {
      name: `${I18N}.translate_button_label`,
    });
    await user.click(asked);
    // The hook's own flag is up for as long as the translation runs.
    useSkills.mockReturnValue(hook({ skills, translateSkillDescription, translating: true }));
    rerender(<AdminSkillsSection lng="en" />);

    expectBusyAndFocused(asked);
    expect(other).toBeDisabled();
    await user.click(asked);
    expect(translateSkillDescription).toHaveBeenCalledTimes(1);

    useSkills.mockReturnValue(hook({ skills, translateSkillDescription }));
    answer.release({ skill_name: 'invoice-parser', descriptions: { en: 'Parses invoices' } });
    rerender(<AdminSkillsSection lng="en" />);
    await waitFor(() => expect(asked).not.toHaveAttribute('aria-busy'));
    expect(other).toBeEnabled();
  });

  it('keeps the download button focused and refuses a second download while one runs', async () => {
    const answer = deferred<void>();
    const downloadSkill = vi.fn<SkillsHook['downloadSkill']>(() => answer.promise);
    useSkills.mockReturnValue(hook({ downloadSkill }));
    const { user } = render();
    const download = screen.getByRole('button', { name: `${I18N}.download_button` });
    await user.click(download);

    await waitFor(() => expect(download).toHaveAttribute('aria-busy', 'true'));
    expectBusyAndFocused(download);
    await user.click(download);
    expect(downloadSkill).toHaveBeenCalledTimes(1);

    answer.release();
    await waitFor(() => expect(download).not.toHaveAttribute('aria-busy'));
  });

  it('keeps the description save focused and refuses a second save while one runs', async () => {
    const updateAdminSkillDescription = vi.fn().mockResolvedValue({ ok: true });
    const skills = [skill({ descriptions: { en: 'English text', fr: 'Texte FR' } })];
    useSkills.mockReturnValue(hook({ skills, updateAdminSkillDescription }));
    const { user, rerender } = render();
    await user.click(screen.getByRole('button', { name: `${I18N}.edit_description_button` }));
    const submit = await screen.findByRole('button', { name: `${I18N}.edit_description_submit` });
    submit.focus();

    useSkills.mockReturnValue(
      hook({ skills, updateAdminSkillDescription, updatingDescription: true })
    );
    rerender(<AdminSkillsSection lng="en" />);

    expect(submit).toHaveAccessibleName(`${I18N}.edit_description_saving`);
    expectBusyAndFocused(submit);
    await user.click(submit);
    expect(updateAdminSkillDescription).not.toHaveBeenCalled();
  });

  it('keeps an edit button able to take the keyboard back, refusing a second edit meanwhile', async () => {
    // A dialog closed while its description saves gives the focus back to its edit button.
    useSkills.mockReturnValue(hook({ updatingDescription: true }));
    const { user } = render();
    const edit = screen.getByRole('button', { name: `${I18N}.edit_description_button` });
    edit.focus();

    expect(edit).toHaveAttribute('aria-disabled', 'true');
    expect(edit).not.toBeDisabled();
    expect(edit).toHaveFocus();
    await user.click(edit);
    expect(screen.queryByPlaceholderText(`${I18N}.edit_description_label`)).toBeNull();
  });
});
