/**
 * ComposioToolsDialog — which tools of a Composio toolkit its server exposes (ADR-413):
 * one box each, the tools that only read badged, the server's current choice checked.
 * Saving sends the choice in the toolkit's order; an empty choice or one past the cap
 * is refused before anything is sent, and said.
 */

import { createInstance } from 'i18next';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type { ComposioTools } from '@/lib/composio';

const tools = vi.hoisted(() => ({ read: vi.fn() }));
const actions = vi.hoisted(() => ({
  connect: vi.fn(),
  verify: vi.fn(),
  repair: vi.fn(),
  chooseTools: vi.fn(),
  disconnect: vi.fn(),
}));
vi.mock('@/hooks/useComposio', async importOriginal => {
  const original = await importOriginal<typeof import('@/hooks/useComposio')>();
  return { ...original, useComposioTools: tools.read, useComposioActions: () => actions };
});
const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

import en from '../../../../locales/en/translation.json';
import { ComposioToolsDialog } from '../ComposioToolsDialog';

const english = createInstance();
await english.init({
  lng: 'en',
  interpolation: { escapeValue: false },
  resources: { en: { translation: en } },
});
const C = en.settings.mcp.composio;

const ANSWER: ComposioTools = {
  cap: 2,
  tools: [
    {
      slug: 'GMAIL_SEND',
      name: 'Send',
      description: 'Send a mail.',
      read_only: false,
      exposed: false,
    },
    {
      slug: 'GMAIL_LIST',
      name: 'List',
      description: 'List mails.',
      read_only: true,
      exposed: true,
    },
    {
      slug: 'GMAIL_READ',
      name: 'Read',
      description: 'Read a mail.',
      read_only: true,
      exposed: false,
    },
  ],
};

const onSaved = vi.fn();

function render() {
  tools.read.mockReturnValue({ data: ANSWER, loading: false, refreshing: false, error: null });
  return renderWithProviders(
    <ComposioToolsDialog
      serverId="s1"
      name="Gmail"
      ownerId="owner"
      onSaved={onSaved}
      onClose={vi.fn()}
      t={english.t}
    />
  );
}

const box = (name: string) => screen.getByRole('checkbox', { name });
const save = () => screen.getByRole('button', { name: C.tools_save });

beforeEach(() => {
  vi.clearAllMocks();
  actions.chooseTools.mockResolvedValue(undefined);
});

describe('ComposioToolsDialog', () => {
  it('checks what the server exposes and badges the tools that only read', () => {
    render();

    expect((box('List') as HTMLInputElement).checked).toBe(true);
    expect((box('Send') as HTMLInputElement).checked).toBe(false);
    const read = box('Read').closest('li');
    expect(read && within(read).getByText(C.tools_read_only)).toBeTruthy();
  });

  it('saves the choice in the toolkit order', async () => {
    const { user } = render();

    await user.click(box('Send'));
    await user.click(save());

    await waitFor(() =>
      expect(actions.chooseTools).toHaveBeenCalledWith('s1', ['GMAIL_SEND', 'GMAIL_LIST'])
    );
    expect(onSaved).toHaveBeenCalledTimes(1);
    expect(toast.success).toHaveBeenCalledWith('The tools of Gmail are saved.');
  });

  it('refuses an empty choice before sending anything, and says so', async () => {
    const { user } = render();

    await user.click(box('List'));
    await user.click(save());

    expect(screen.getByText(C.tools_none)).toBeTruthy();
    expect(save().getAttribute('aria-disabled')).toBe('true');
    expect(actions.chooseTools).not.toHaveBeenCalled();
  });

  it('refuses a choice past the cap before sending anything, and says so', async () => {
    const { user } = render();

    await user.click(box('Send'));
    await user.click(box('Read'));
    await user.click(save());

    expect(screen.getByText('At most 2 tools.')).toBeTruthy();
    expect(actions.chooseTools).not.toHaveBeenCalled();
  });

  it('says a refused save by its reason', async () => {
    const { ApiError } = await import('@/lib/api-client');
    actions.chooseTools.mockRejectedValue(
      new ApiError('No', 400, { detail: { error_code: 'COMPOSIO_TOOLS_INVALID' } })
    );
    const { user } = render();

    await user.click(save());

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(C.errors.composio_tools_invalid));
    expect(onSaved).not.toHaveBeenCalled();
  });
});
