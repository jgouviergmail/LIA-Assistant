/**
 * PluginsSettings — Agent Plugins section (ADR-225).
 *
 * Pins the section's four behaviors: empty state, installed-plugin listing
 * with component-count badges, the group-uninstall confirm flow, and the
 * import report dialog where a skipped component always shows its translated
 * taxonomy reason (anti-false-success doctrine).
 *
 * The section renders as an open card (ADR-227), so its body is visible on
 * mount — there is no disclosure step to perform first.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor, userEvent } from '@/__tests__/test-utils';

// Nested capability controls need a stable instance configuration; this
// fixture tests the component, not useAppConfig's network/error lifecycle.
// Two of them, each the same object on every render: an instance that offers
// the skills, and one whose operator switched them off.
const { instance } = vi.hoisted(() => ({ instance: { skillsOffered: true } }));
vi.mock('@/hooks/useAppConfig', async importOriginal => {
  const original = await importOriginal<typeof import('@/hooks/useAppConfig')>();
  const { appConfigFixture } = await import('@/__tests__/fixtures/app-config');
  const offered = appConfigFixture({ features: { skills_enabled: true } });
  const withdrawn = appConfigFixture({ features: { skills_enabled: false } });
  const useAppConfig: typeof original.useAppConfig = (enabled = true) => ({
    config: enabled ? (instance.skillsOffered ? offered : withdrawn) : null,
    loading: false,
    error: null,
  });
  return { ...original, useAppConfig };
});

const { usePlugins } = vi.hoisted(() => ({ usePlugins: vi.fn() }));
vi.mock('@/hooks/usePlugins', async importOriginal => {
  const original = await importOriginal<typeof import('@/hooks/usePlugins')>();
  return { ...original, usePlugins };
});
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));
// The keys panel has tests of its own (SkillKeysPanel.test.tsx): here, WHOSE keys it is given.
vi.mock('@/components/settings/skill-keys/SkillKeysPanel', () => ({
  SkillKeysPanel: ({
    scope,
    offered,
  }: {
    scope: { kind: string; id: string };
    offered: boolean;
  }) => (
    <div
      data-testid="skill-keys"
      data-scope={`${scope.kind}:${scope.id}`}
      data-offered={String(offered)}
    />
  ),
}));

import { PluginsSettings } from '../PluginsSettings';
import type {
  usePlugins as usePluginsFn,
  InstalledPlugin,
  PluginImportReport,
} from '@/hooks/usePlugins';

type PluginsHook = ReturnType<typeof usePluginsFn>;

function plugin(over: Partial<InstalledPlugin> = {}): InstalledPlugin {
  return {
    id: 'p-1',
    name: 'acme.tools',
    version: '1.2.0',
    description: 'Acme developer tools',
    spec_version: '1.0.0',
    skill_names: ['summarize'],
    server_names: ['acme.tools:api'],
    created_at: null,
    updated_at: null,
    ...over,
  };
}

function report(over: Partial<PluginImportReport> = {}): PluginImportReport {
  return {
    plugin_id: 'p-1',
    name: 'acme.tools',
    version: '1.2.0',
    description: null,
    updated: false,
    components: [],
    warnings: [],
    ...over,
  };
}

function hook(over: Partial<PluginsHook> = {}): PluginsHook {
  return {
    ownerId: 'owner',
    hasLoaded: true,
    plugins: [plugin()],
    total: 1,
    loading: false,
    error: null,
    refetch: vi.fn(),
    importPlugin: vi.fn().mockResolvedValue(report()),
    importFromUrl: vi.fn().mockResolvedValue(report()),
    importingFromUrl: false,
    uninstallPlugin: vi.fn().mockResolvedValue(undefined),
    uninstalling: false,
    ...over,
  };
}

function renderSection() {
  return renderWithProviders(<PluginsSettings lng="en" />);
}

beforeEach(() => {
  vi.clearAllMocks();
  instance.skillsOffered = true;
});

describe('PluginsSettings', () => {
  it('reports saved import with pending predecessor-file cleanup', async () => {
    usePlugins.mockReturnValue(
      hook({ importFromUrl: vi.fn().mockResolvedValue(report({ file_cleanup_pending: true })) })
    );
    renderSection();
    const user = userEvent.setup();
    await user.type(
      screen.getByRole('textbox', { name: 'settings.plugins.import_url' }),
      'https://example.com/plugin.zip'
    );
    await user.click(screen.getByRole('button', { name: 'settings.plugins.import_url' }));
    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent('settings.plugins.file_cleanup_pending')
    );
  });
  it('retires a previous account import report and typed address immediately', async () => {
    usePlugins.mockReturnValue(hook({ ownerId: 'owner' }));
    const { rerender } = renderSection();
    const user = userEvent.setup();
    await user.type(
      screen.getByRole('textbox', { name: 'settings.plugins.import_url' }),
      'https://example.com/private.zip'
    );
    await user.click(screen.getByRole('button', { name: 'settings.plugins.import_url' }));
    await waitFor(() => expect(screen.getByRole('dialog')).toBeInTheDocument());
    usePlugins.mockReturnValue(hook({ ownerId: 'other' }));
    rerender(<PluginsSettings lng="en" />);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'settings.plugins.import_url' })).toHaveValue('');
  });

  it('retains the plugin row while an owned refresh is in flight', async () => {
    usePlugins.mockReturnValue(hook({ ownerId: 'owner', hasLoaded: true }));
    const { rerender } = renderSection();
    const action = screen.getByRole('button', { name: 'settings.plugins.uninstall_aria' });
    action.focus();
    usePlugins.mockReturnValue(hook({ ownerId: 'owner', hasLoaded: true, loading: true }));
    rerender(<PluginsSettings lng="en" />);
    expect(action).toHaveFocus();
    expect(action).toBeInTheDocument();
  });
  it('shows the empty state when no plugin is installed', () => {
    usePlugins.mockReturnValue(hook({ plugins: [], total: 0 }));
    renderSection();

    expect(screen.getByText('settings.plugins.empty')).toBeInTheDocument();
  });

  it('lists installed plugins with version and component-count badges', () => {
    usePlugins.mockReturnValue(hook());
    renderSection();

    expect(screen.getByText('acme.tools')).toBeInTheDocument();
    expect(screen.getByText('v1.2.0')).toBeInTheDocument();
    expect(screen.getByText('settings.plugins.skills_count')).toBeInTheDocument();
    expect(screen.getByText('settings.plugins.servers_count')).toBeInTheDocument();
  });

  it('opens the keys every skill of a plugin reads — for a plugin that installed skills', async () => {
    usePlugins.mockReturnValue(
      hook({
        plugins: [plugin(), plugin({ id: 'p-2', name: 'servers.only', skill_names: [] })],
      })
    );
    renderSection();
    const user = userEvent.setup();

    // A key is read by a skill's command: of the two plugins, the one that
    // installed a skill alone offers its keys.
    const open = screen.getAllByRole('button', { name: 'settings.skills.keys.open_aria' });
    expect(open).toHaveLength(1);
    await user.click(open[0]);

    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    // The PLUGIN's scope: typed once, read by all its skills.
    expect(screen.getByTestId('skill-keys')).toHaveAttribute('data-scope', 'plugin:p-1');
    expect(screen.getByTestId('skill-keys')).toHaveAttribute('data-offered', 'true');
  });

  it('still opens the keys of a plugin once the skills are switched off, the act withdrawn', async () => {
    // A plugin's keys are its skills' keys: their switch closes keeping one, never
    // the keys already kept (ADR-280) — the door is read here and passed down.
    instance.skillsOffered = false;
    usePlugins.mockReturnValue(hook());
    renderSection();
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'settings.skills.keys.open_aria' }));

    expect(await screen.findByTestId('skill-keys')).toHaveAttribute('data-offered', 'false');
  });

  it('uninstalls through an explicit confirmation dialog', async () => {
    const uninstallPlugin = vi.fn().mockResolvedValue(undefined);
    usePlugins.mockReturnValue(hook({ uninstallPlugin }));
    const user = userEvent.setup();
    renderSection();

    await user.click(screen.getByRole('button', { name: /settings.plugins.uninstall_aria/ }));
    expect(screen.getByText('settings.plugins.uninstall_confirm_title')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /^settings.plugins.uninstall$/ }));

    await waitFor(() => expect(uninstallPlugin).toHaveBeenCalledWith('p-1'));
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
  });

  it('shows the import report with the reason of every skipped component', async () => {
    const importPlugin = vi.fn().mockResolvedValue(
      report({
        components: [
          { kind: 'skill', key: 'summarize', status: 'installed', issues: [] },
          {
            kind: 'mcp_server',
            key: 'local',
            status: 'skipped',
            issues: [{ code: 'server_transport_unsupported', field: 'local', detail: null }],
          },
        ],
      })
    );
    usePlugins.mockReturnValue(hook({ importPlugin }));
    const user = userEvent.setup();
    const { container } = renderSection();

    const input = container.querySelector('[data-testid="plugin-file-input"]');
    expect(input).not.toBeNull();
    await user.upload(
      input as HTMLInputElement,
      new File(['zip-bytes'], 'plugin.zip', { type: 'application/zip' })
    );

    await waitFor(() =>
      expect(screen.getByText('settings.plugins.report_title')).toBeInTheDocument()
    );
    expect(screen.getByText('summarize')).toBeInTheDocument();
    expect(screen.getByText('local')).toBeInTheDocument();
    expect(screen.getByText('settings.plugins.status.installed')).toBeInTheDocument();
    expect(screen.getByText('settings.plugins.status.skipped')).toBeInTheDocument();
    expect(
      screen.getByText('settings.plugins.reasons.server_transport_unsupported')
    ).toBeInTheDocument();
    expect(toast.success).toHaveBeenCalled();
  });

  it('surfaces an import failure as an error toast, never silently', async () => {
    const importPlugin = vi.fn().mockRejectedValue(new Error('Invalid plugin package'));
    usePlugins.mockReturnValue(hook({ importPlugin }));
    const user = userEvent.setup();
    const { container } = renderSection();

    const input = container.querySelector('[data-testid="plugin-file-input"]');
    await user.upload(
      input as HTMLInputElement,
      new File(['zip'], 'plugin.zip', { type: 'application/zip' })
    );

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Invalid plugin package'));
    expect(screen.queryByText('settings.plugins.report_title')).not.toBeInTheDocument();
  });
});

it('shows a retryable first-load error instead of claiming the plugin list is empty', async () => {
  const refetch = vi.fn();
  usePlugins.mockReturnValue(
    hook({ plugins: [], hasLoaded: false, error: new Error('offline'), refetch })
  );
  const { user } = renderWithProviders(<PluginsSettings lng="en" />);
  expect(screen.getByRole('alert')).toHaveTextContent('settings.plugins.load_error');
  expect(screen.queryByText('settings.plugins.empty')).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'common.retry' }));
  expect(refetch).toHaveBeenCalledOnce();
});
it('retains the installed list when a refresh fails', () => {
  usePlugins.mockReturnValue(hook({ error: new Error('offline') }));
  renderWithProviders(<PluginsSettings lng="en" />);
  expect(screen.getByRole('alert')).toBeVisible();
  expect(screen.getByText('acme.tools')).toBeVisible();
});
