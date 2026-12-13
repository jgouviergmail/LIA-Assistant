/**
 * ComposioSetupDialog — a toolkit's auth config, created in the person's own Composio
 * project (ADR-413): the steps (the app to create at the provider, the redirect address to
 * register there), the values its description names — secrets hidden, required ones
 * checked before anything is sent — and one request; a project that already holds one
 * connects at once.
 */

import { createInstance } from 'i18next';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type { ComposioSetupForm } from '@/lib/composio';

const setup = vi.hoisted(() => ({ read: vi.fn() }));
const actions = vi.hoisted(() => ({
  connect: vi.fn(),
  verify: vi.fn(),
  repair: vi.fn(),
  chooseTools: vi.fn(),
  disconnect: vi.fn(),
  createSetup: vi.fn(),
}));
vi.mock('@/hooks/useComposio', async importOriginal => {
  const original = await importOriginal<typeof import('@/hooks/useComposio')>();
  return { ...original, useComposioSetup: setup.read, useComposioActions: () => actions };
});
const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

import en from '../../../../locales/en/translation.json';
import { ComposioSetupDialog } from '../ComposioSetupDialog';

const english = createInstance();
await english.init({
  lng: 'en',
  interpolation: { escapeValue: false },
  resources: { en: { translation: en } },
});
const S = en.settings.mcp.composio.setup;
const REDIRECT = 'https://backend.composio.dev/api/v1/auth-apps/add';

function form(over: Partial<ComposioSetupForm> = {}): ComposioSetupForm {
  return {
    slug: 'spotify',
    name: 'Spotify',
    configured: false,
    schemes: [
      {
        mode: 'OAUTH2',
        redirect_uri: REDIRECT,
        fields: [
          {
            name: 'client_id',
            label: 'Client id',
            description: 'Client id of the app',
            required: true,
            secret: false,
            default: null,
          },
          {
            name: 'client_secret',
            label: 'Client secret',
            description: 'Client secret of the app',
            required: true,
            secret: true,
            default: null,
          },
          {
            name: 'scopes',
            label: 'Scopes',
            description: 'Scopes, comma separated',
            required: false,
            secret: false,
            default: 'user-read-email',
          },
        ],
      },
    ],
    ...over,
  };
}

const onReady = vi.fn();
const onClose = vi.fn();

function render(answer: ComposioSetupForm | undefined = form()) {
  setup.read.mockReturnValue({
    data: answer,
    loading: answer === undefined,
    error: null,
    refetch: vi.fn(),
  });
  return renderWithProviders(
    <ComposioSetupDialog
      slug="spotify"
      name="Spotify"
      ownerId="owner"
      onReady={onReady}
      onClose={onClose}
      t={english.t}
    />
  );
}

beforeEach(() => vi.clearAllMocks());

describe('ComposioSetupDialog', () => {
  it('says what to create at the provider and the address to register there', () => {
    render();

    const dialog = screen.getByRole('dialog', { name: 'Set up Spotify in your Composio project' });
    expect(within(dialog).getByText(S.step_app.replace('{{name}}', 'Spotify'))).toBeVisible();
    expect(within(dialog).getByText(REDIRECT)).toBeVisible();
    expect(within(dialog).getByRole('button', { name: S.redirect_copy })).toBeVisible();
    expect(within(dialog).getByText(S.privacy)).toBeVisible();
  });

  it('names the known fields in the person language and hides a secret', () => {
    render();

    expect(screen.getByLabelText(S.fields.client_id)).toHaveAttribute('type', 'text');
    const secret = screen.getByLabelText(S.fields.client_secret);
    expect(secret).toHaveAttribute('type', 'password');
    expect(secret).toHaveAttribute('autocomplete', 'off');
    // The vendor's own words describe it, said in English.
    expect(screen.getByText('Client secret of the app')).toHaveAttribute('lang', 'en');
  });

  it('refuses before anything is sent while a required value is missing', async () => {
    const { user } = render();

    await user.type(screen.getByLabelText(S.fields.client_id), 'my-id');
    await user.click(screen.getByRole('button', { name: S.save }));

    expect(actions.createSetup).not.toHaveBeenCalled();
    expect(screen.getByLabelText(S.fields.client_secret)).toHaveAttribute('aria-invalid', 'true');
  });

  it('sends the values once, then lets the connection proceed', async () => {
    actions.createSetup.mockResolvedValue(undefined);
    const { user } = render();

    await user.type(screen.getByLabelText(S.fields.client_id), 'my-id');
    await user.type(screen.getByLabelText(S.fields.client_secret), 'my-secret');
    await user.click(screen.getByRole('button', { name: S.save }));

    expect(actions.createSetup).toHaveBeenCalledTimes(1);
    expect(actions.createSetup).toHaveBeenCalledWith('spotify', 'OAUTH2', {
      client_id: 'my-id',
      client_secret: 'my-secret',
    });
    expect(onReady).toHaveBeenCalledTimes(1);
  });

  it('keeps the values and says the refusal when Composio refuses', async () => {
    actions.createSetup.mockRejectedValue(
      new ApiError('Refused', 422, { detail: { error_code: 'COMPOSIO_SETUP_INVALID' } })
    );
    const { user } = render();

    await user.type(screen.getByLabelText(S.fields.client_id), 'my-id');
    await user.type(screen.getByLabelText(S.fields.client_secret), 'my-secret');
    await user.click(screen.getByRole('button', { name: S.save }));

    expect(toast.error).toHaveBeenCalledWith(
      en.settings.mcp.composio.errors.composio_setup_invalid
    );
    expect(screen.getByLabelText(S.fields.client_id)).toHaveValue('my-id');
    expect(onReady).not.toHaveBeenCalled();
  });

  it('goes on to connect when the project turns out to hold a config already', async () => {
    // A creation whose answer was lost may have landed: the goal is met, the act resumes.
    actions.createSetup.mockRejectedValue(
      new ApiError('Refused', 409, { detail: { error_code: 'COMPOSIO_SETUP_EXISTS' } })
    );
    const { user } = render();

    await user.type(screen.getByLabelText(S.fields.client_id), 'my-id');
    await user.type(screen.getByLabelText(S.fields.client_secret), 'my-secret');
    await user.click(screen.getByRole('button', { name: S.save }));

    expect(onReady).toHaveBeenCalledTimes(1);
    expect(toast.info).toHaveBeenCalledWith(S.already.replace('{{name}}', 'Spotify'));
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('connects at once a toolkit whose project already holds its config', async () => {
    const { user } = render(form({ configured: true }));

    expect(screen.queryByLabelText(S.fields.client_id)).toBeNull();
    await user.click(screen.getByRole('button', { name: S.connect }));

    expect(onReady).toHaveBeenCalledTimes(1);
  });

  it('lets the person choose the sign-in method a toolkit offers', async () => {
    const twoModes = form();
    twoModes.schemes.push({
      mode: 'S2S_OAUTH2',
      redirect_uri: null,
      fields: [{ ...twoModes.schemes[0].fields[0] }],
    });
    const { user } = render(twoModes);

    await user.click(screen.getByRole('button', { name: new RegExp(S.modes.s2s_oauth2) }));

    expect(screen.queryByText(REDIRECT)).toBeNull();
    expect(screen.queryByLabelText(S.fields.client_secret)).toBeNull();
  });
});
