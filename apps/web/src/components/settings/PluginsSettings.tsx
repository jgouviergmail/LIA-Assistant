'use client';

import { PluginImportReportDetails } from './PluginImportReportDetails';

import { useRef } from 'react';
import { useApplicationAccountState } from '@/hooks/useApplicationAccountState';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { Puzzle, Trash2, Link2, Upload, Blocks, Server, Send, KeyRound } from '@/lib/icons';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { CapabilityProvenance } from '@/components/peers/CapabilityProvenance';
import { CapabilitySharingDialog } from '@/components/peers/CapabilitySharingDialog';
import { useCapabilitySharing } from '@/hooks/useCapabilitySharing';
import { blockedRecipients } from '@/lib/capability-sharing';
import { useApplicationAccountToast } from '@/hooks/useApplicationAccountToast';
import { useAppConfig } from '@/hooks/useAppConfig';
import { capabilityAvailable } from '@/lib/capability-availability';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { useTranslation } from '@/i18n/client';
import { type Language } from '@/i18n/settings';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { SkillKeysPanel } from '@/components/settings/skill-keys/SkillKeysPanel';
import { usePlugins, type InstalledPlugin, type PluginImportReport } from '@/hooks/usePlugins';
import type { TextTranslator } from '@/i18n/types';

interface PluginsSettingsProps {
  lng: Language;
}

type Translator = TextTranslator;

/** One installed plugin row: identity, component-count badges, uninstall. */
function PluginRow({
  plugin,
  t,
  uninstalling,
  onUninstall,
  onShare,
  onKeys,
  lng,
}: {
  plugin: InstalledPlugin;
  t: Translator;
  uninstalling: boolean;
  onUninstall: (plugin: InstalledPlugin) => void;
  onShare?: (plugin: InstalledPlugin) => void;
  /** Opens the keys every skill of the plugin reads (ADR-327 amendment 2026-12-04). */
  onKeys: (plugin: InstalledPlugin) => void;
  lng: Language;
}) {
  const actions: RowAction[] = [
    {
      key: 'uninstall',
      label: t('settings.plugins.uninstall_aria', { name: plugin.name }),
      icon: Trash2,
      tone: 'destructive',
      loading: uninstalling,
      onSelect: () => onUninstall(plugin),
    },
  ];
  if (onShare)
    actions.unshift({
      key: 'share',
      label: t('settings.capability_share.action', { name: plugin.name }),
      icon: Send,
      onSelect: () => onShare(plugin),
    });
  // A key is read by a skill's command: a plugin that installed none has no use for one.
  if (plugin.skill_names.length > 0)
    actions.unshift({
      key: 'keys',
      label: t('settings.skills.keys.open_aria', { name: plugin.name }),
      menuText: t('settings.skills.keys.title'),
      icon: KeyRound,
      onSelect: () => onKeys(plugin),
    });
  const provenance = Boolean(plugin.shared_origin) || Boolean(plugin.shared_with?.length);
  return (
    <li className="flex flex-col gap-2 rounded-lg border p-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="truncate font-medium">{plugin.name}</span>
            {plugin.version && (
              <Badge variant="outline" className="font-mono text-xs">
                v{plugin.version}
              </Badge>
            )}
          </div>
          {plugin.description && (
            <p className="mt-0.5 line-clamp-2 text-sm text-muted-foreground">
              {plugin.description}
            </p>
          )}
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            <Badge variant="outline" className="gap-1">
              <Blocks className="h-3 w-3" aria-hidden="true" />
              {t('settings.plugins.skills_count', { count: plugin.skill_names.length })}
            </Badge>
            <Badge variant="outline" className="gap-1">
              <Server className="h-3 w-3" aria-hidden="true" />
              {t('settings.plugins.servers_count', { count: plugin.server_names.length })}
            </Badge>
          </div>
        </div>
        <RowActions
          actions={actions}
          menuLabel={t('common.actions_for', { name: plugin.name })}
          className="shrink-0 self-end sm:self-center"
        />
      </div>
      {/* Who it came from, whom it went to: under a rule (owner request 2026-10-24). */}
      {provenance && (
        <div className="border-t pt-2">
          <CapabilityProvenance
            origin={plugin.shared_origin}
            sharedWith={plugin.shared_with}
            lng={lng}
          />
        </div>
      )}
    </li>
  );
}

/** Import report dialog — every component outcome, never silent (ADR-225). */
function ImportReportDialog({
  report,
  t,
  onClose,
}: {
  report: PluginImportReport | null;
  t: Translator;
  onClose: () => void;
}) {
  return (
    <Dialog open={report !== null} onOpenChange={open => !open && onClose()}>
      <DialogContent className="max-h-[80dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>
            {t('settings.plugins.report_title', { name: report?.name ?? '' })}
          </DialogTitle>
          <DialogDescription>{t('settings.plugins.report_description')}</DialogDescription>
        </DialogHeader>
        <PluginImportReportDetails report={report} t={t} />
      </DialogContent>
    </Dialog>
  );
}

/** The keys every skill of one plugin reads, typed once (ADR-327 amendment 2026-12-04). */
function PluginKeysDialog({
  plugin,
  offered,
  t,
  onClose,
}: {
  plugin: InstalledPlugin | null;
  /** Whether the instance offers the skills now: keeping a key is their act (ADR-280). */
  offered: boolean;
  t: Translator;
  onClose: () => void;
}) {
  return (
    <Dialog open={plugin !== null} onOpenChange={open => !open && onClose()}>
      <DialogContent className="max-h-[85dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>
            {t('settings.skills.keys.plugin_dialog_title', { name: plugin?.name ?? '' })}
          </DialogTitle>
          <DialogDescription>
            {t('settings.skills.keys.plugin_dialog_description')}
          </DialogDescription>
        </DialogHeader>
        {/* The dialog names it: the panel draws no title of its own. */}
        {plugin && (
          <SkillKeysPanel
            scope={{ kind: 'plugin', id: plugin.id }}
            t={t}
            offered={offered}
            standalone
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

/** Uninstall confirmation — a destructive group removal states its scope. */
function UninstallConfirmDialog({
  plugin,
  t,
  onCancel,
  onConfirm,
}: {
  plugin: InstalledPlugin | null;
  t: Translator;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <AlertDialog open={plugin !== null} onOpenChange={open => !open && onCancel()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {t('settings.plugins.uninstall_confirm_title', { name: plugin?.name ?? '' })}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {t('settings.plugins.uninstall_confirm_description', {
              skills: plugin?.skill_names.length ?? 0,
              servers: plugin?.server_names.length ?? 0,
            })}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction
            className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            onClick={onConfirm}
          >
            {t('settings.plugins.uninstall')}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/**
 * Agent Plugins settings section (agent-plugins.org v1.0.0, ADR-225).
 *
 * Install portable plugins (zip upload or https URL) bringing skills and
 * streamable-http MCP servers; list installed plugins with their components;
 * uninstall as a group. Every install shows the full per-component report —
 * skipped components display their translated taxonomy reason, never silence.
 */
export function PluginsSettings({ lng }: PluginsSettingsProps) {
  const { t } = useTranslation(lng);
  const {
    plugins,
    loading,
    importPlugin,
    importFromUrl,
    importingFromUrl,
    uninstallPlugin,
    uninstalling,
    ownerId,
    hasLoaded,
    error,
    refetch,
  } = usePlugins();
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const sharing = useCapabilitySharing(ownerId);
  // A plugin's keys are its skills' keys: their switch closes the act of keeping one,
  // never the keys already kept (the door, read where the panel is mounted).
  const { config } = useAppConfig();
  const keysOffered = capabilityAvailable(config, 'skills');
  const sharingEnabled = sharing.enabled;
  const toast = useApplicationAccountToast(ownerId);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useApplicationAccountState(ownerId, false);
  const [importUrl, setImportUrl] = useApplicationAccountState<string>(ownerId, '');
  const [report, setReport] = useApplicationAccountState<PluginImportReport | null>(ownerId, null);
  const [pluginToUninstall, setPluginToUninstall] =
    useApplicationAccountState<InstalledPlugin | null>(ownerId, null);
  const [pluginForKeys, setPluginForKeys] = useApplicationAccountState<InstalledPlugin | null>(
    ownerId,
    null
  );

  const handleReport = (result: PluginImportReport) => {
    if (!isCurrent()) return;
    setReport(result);
    toast.success(
      t(result.updated ? 'settings.plugins.update_success' : 'settings.plugins.import_success', {
        name: result.name,
      })
    );
  };

  const handleFileChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
    if (!isCurrent() || uploading) return;
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    setUploading(true);
    try {
      handleReport(await importPlugin(file));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('settings.plugins.import_error'));
    } finally {
      setUploading(false);
    }
  };

  const handleUrlImport = async () => {
    if (!isCurrent() || importingFromUrl) return;
    const url = importUrl.trim();
    if (!url) return;
    try {
      const result = await importFromUrl(url);
      if (result) {
        setImportUrl('');
        handleReport(result);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('settings.plugins.import_error'));
    }
  };

  const handleUninstall = async () => {
    if (!isCurrent() || uninstalling || !pluginToUninstall) return;
    const name = pluginToUninstall.name;
    setPluginToUninstall(null);
    try {
      await uninstallPlugin(pluginToUninstall.id);
      toast.success(t('settings.plugins.uninstall_success', { name }));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('settings.plugins.uninstall_error'));
    }
  };

  return (
    <SettingsSection
      value="plugins"
      title={t('settings.plugins.title')}
      description={t('settings.plugins.description')}
      icon={Puzzle}
    >
      {/* Import controls */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <input
          key={ownerId}
          ref={fileInputRef}
          type="file"
          accept=".zip"
          className="hidden"
          data-testid="plugin-file-input"
          aria-label={t('settings.plugins.import_file')}
          onChange={handleFileChange}
        />
        <Button
          variant="outline"
          size="sm"
          aria-disabled={uploading}
          onClick={() => {
            if (isCurrent() && !uploading) fileInputRef.current?.click();
          }}
        >
          {uploading ? (
            <LoadingSpinner className="mr-2 h-4 w-4" />
          ) : (
            <Upload className="mr-2 h-4 w-4" aria-hidden="true" />
          )}
          {t('settings.plugins.import_file')}
        </Button>
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <Input
            type="url"
            inputMode="url"
            value={importUrl}
            placeholder={t('settings.plugins.url_placeholder')}
            aria-label={t('settings.plugins.import_url')}
            onChange={e => setImportUrl(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter') void handleUrlImport();
            }}
          />
          <Button
            variant="outline"
            size="sm"
            aria-disabled={importingFromUrl || !importUrl.trim()}
            onClick={() => void handleUrlImport()}
          >
            {importingFromUrl ? (
              <LoadingSpinner className="mr-2 h-4 w-4" />
            ) : (
              <Link2 className="mr-2 h-4 w-4" aria-hidden="true" />
            )}
            {t('settings.plugins.import_url')}
          </Button>
        </div>
      </div>

      {error ? (
        <div role="alert" className="space-y-2 text-sm text-destructive">
          <p>{t('settings.plugins.load_error')}</p>
          {/* `loading` is any read of the list in flight (`usePlugins`). */}
          <RetryButton size="sm" busy={loading} onRetry={() => void refetch()}>
            {t('common.retry')}
          </RetryButton>
        </div>
      ) : null}
      {/* Installed plugins */}
      {loading && !hasLoaded ? (
        <div className="flex justify-center py-8">
          <LoadingSpinner className="h-6 w-6" />
        </div>
      ) : !hasLoaded && error ? null : plugins.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">
          {t('settings.plugins.empty')}
        </p>
      ) : (
        <ul className="mt-4 space-y-3" aria-busy={loading}>
          {plugins.map(plugin => (
            <PluginRow
              key={plugin.id}
              plugin={plugin}
              t={t}
              uninstalling={uninstalling}
              onUninstall={setPluginToUninstall}
              onKeys={setPluginForKeys}
              lng={lng}
              onShare={
                sharingEnabled
                  ? plugin =>
                      sharing.share({
                        kind: 'plugin',
                        id: plugin.id,
                        name: plugin.name,
                        blockedRecipientIds: blockedRecipients(plugin.shared_with),
                      })
                  : undefined
              }
            />
          ))}
        </ul>
      )}

      <ImportReportDialog report={report} t={t} onClose={() => setReport(null)} />
      <PluginKeysDialog
        plugin={pluginForKeys}
        offered={keysOffered}
        t={t}
        onClose={() => setPluginForKeys(null)}
      />
      <CapabilitySharingDialog sharing={sharing} ownerId={ownerId} enabled={sharingEnabled} />
      <UninstallConfirmDialog
        plugin={pluginToUninstall}
        t={t}
        onCancel={() => setPluginToUninstall(null)}
        onConfirm={() => void handleUninstall()}
      />
    </SettingsSection>
  );
}
