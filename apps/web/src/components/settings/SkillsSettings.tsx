'use client';

/**
 * SkillsSettings — thin section shell for the skills gallery (UXR Lot 10).
 *
 * Owns the data hook, the section toolbar, the two scope folds (`Disclosure`),
 * the selected-skill modal, the URL-import dialog, the skill library (ADR-327),
 * the delete confirmation, and a skill's life (lot 14): the proposal to switch
 * off the dormant skills and the restoration of a previous version. Rendering
 * lives in SkillGallery / SkillDetailModal / ImportFromUrlDialog /
 * SkillLibraryDialog / DormantSkillsNotice / SkillRestoreDialog (CC budgets —
 * keep this file orchestration-only).
 */

import { useMemo, useRef, useState } from 'react';
import {
  Blocks,
  BookOpen,
  Library,
  Link2,
  ShieldCheck,
  Upload,
  UserRound,
  type LucideIcon,
} from '@/lib/icons';
import { LoadingSpinner } from '@/components/ui/loading-spinner';

import { Disclosure } from '@/components/ui/disclosure';
import { EmptyState } from '@/components/ui/empty-state';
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
import { SectionToolbar, type ToolbarAction } from '@/components/settings/SectionToolbar';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { SkillGuideModal } from '@/components/settings/SkillGuideModal';
import { SkillGallery } from '@/components/settings/SkillGallery';
import { SkillDetailModal, type SkillsTranslator } from '@/components/settings/SkillDetailModal';
import { ImportFromUrlDialog } from '@/components/settings/ImportFromUrlDialog';
import { DormantSkillsNotice } from '@/components/settings/DormantSkillsNotice';
import { SkillRestoreDialog } from '@/components/settings/SkillRestoreDialog';
import { SkillLibraryDialog } from '@/components/settings/skill-library/SkillLibraryDialog';
import { useAppConfig } from '@/hooks/useAppConfig';
import { capabilityAvailable } from '@/lib/capability-availability';
import { useSkills, type DormantDecision, type Skill } from '@/hooks/useSkills';
import { dormantSkills } from '@/lib/skill-life';
import { skillLibraryAvailable } from '@/lib/skill-library/availability';
import type { LibraryTab } from '@/lib/skill-library/dialog-state';
import { usePlugins } from '@/hooks/usePlugins';
import { useCapabilitySharing } from '@/hooks/useCapabilitySharing';
import { blockedRecipients } from '@/lib/capability-sharing';
import { CapabilitySharingDialog } from '@/components/peers/CapabilitySharingDialog';
import { toast } from 'sonner';
import type { Language } from '@/i18n/settings';

interface SkillsSettingsProps {
  lng: Language;
}

type Translator = SkillsTranslator;
type SkillsHook = ReturnType<typeof useSkills>;

/** File-import handler factory (CC discipline: one top-level unit per flow). */
function makeImportHandler(deps: {
  t: Translator;
  hook: SkillsHook;
  fileInputRef: React.RefObject<HTMLInputElement | null>;
  setImporting: (value: boolean) => void;
}) {
  const { t, hook, fileInputRef, setImporting } = deps;
  return async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImporting(true);
    try {
      const result = await hook.importSkill(file);
      if (result) {
        toast.success(t('settings.skills.import_success', { name: result.name }));
      }
    } catch (err) {
      const detail = err instanceof Error ? err.message : null;
      toast.error(detail || t('settings.skills.import_error'));
    } finally {
      setImporting(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };
}

/** Zip-download handler factory. */
function makeDownloadHandler(deps: {
  t: Translator;
  hook: SkillsHook;
  setDownloadingName: (value: string | null) => void;
}) {
  const { t, hook, setDownloadingName } = deps;
  return async (skill: Skill) => {
    setDownloadingName(skill.name);
    try {
      await hook.downloadSkill(skill.name, skill.scope === 'admin');
    } catch {
      toast.error(t('settings.skills.download_error'));
    } finally {
      setDownloadingName(null);
    }
  };
}

/** Confirmed-delete handler factory. */
function makeDeleteHandler(deps: {
  t: Translator;
  hook: SkillsHook;
  deletingName: string | null;
  setDeletingName: React.Dispatch<React.SetStateAction<string | null>>;
  onDeleted: (name: string) => void;
}) {
  const { t, hook, deletingName, setDeletingName, onDeleted } = deps;
  return async () => {
    if (!deletingName) return;
    const acted = deletingName;
    try {
      await hook.deleteSkill(acted);
      toast.success(t('settings.skills.delete_success'));
      onDeleted(acted);
    } catch {
      toast.error(t('settings.skills.delete_error'));
    }
    // A confirmation opened meanwhile for another skill stays open: only this one is done.
    setDeletingName(current => (current === acted ? null : current));
  };
}

/** Per-user toggle handler factory. */
function makeToggleHandler(deps: { t: Translator; hook: SkillsHook }) {
  const { t, hook } = deps;
  return async (skill: Skill) => {
    try {
      const result = await hook.toggleSkill(skill.name);
      if (result) {
        toast.success(
          result.enabled_for_user
            ? t('settings.skills.enabled_toast', { name: skill.name })
            : t('settings.skills.disabled_toast', { name: skill.name })
        );
      }
    } catch {
      toast.error(t('settings.skills.toggle_error'));
    }
  };
}

/** Answer to the dormant-skills proposal (lot 14): the server says what it settled. */
function makeDormantHandler(deps: { t: Translator; hook: SkillsHook; proposed: Skill[] }) {
  const { t, hook, proposed } = deps;
  return async (decision: DormantDecision) => {
    const ids = proposed.flatMap(skill => (skill.skill_id ? [skill.skill_id] : []));
    try {
      const result = await hook.settleDormant(ids, decision);
      if (!result) return;
      const count = result.settled.length;
      if (count === 0) {
        toast.info(t('settings.skills.dormant.nothing_settled'));
        return;
      }
      const key = decision === 'keep' ? 'kept_toast' : 'switched_off_toast';
      toast.success(
        t(`settings.skills.dormant.${key}`, { count, days: hook.dormantAfterDays ?? 0 })
      );
    } catch {
      toast.error(t('settings.skills.dormant.error'));
    }
  };
}

/** Confirmed restoration of a previous version (lot 14). */
function makeRestoreHandler(deps: {
  t: Translator;
  hook: SkillsHook;
  setRestoring: (value: Skill | null) => void;
}) {
  const { t, hook, setRestoring } = deps;
  return async (skill: Skill) => {
    try {
      await hook.restorePreviousSkill(skill.name);
      toast.success(t('settings.skills.previous.success', { name: skill.name }));
    } catch {
      toast.error(t('settings.skills.previous.error'));
    } finally {
      setRestoring(null);
    }
  };
}

/** Toast-wrapped skill actions — composition only (branches live above). */
function useSkillsActions(args: {
  t: Translator;
  hook: SkillsHook;
  fileInputRef: React.RefObject<HTMLInputElement | null>;
  /** The skill just deleted. */
  onDeleted: (name: string) => void;
}) {
  const { t, hook, fileInputRef, onDeleted } = args;
  const [importing, setImporting] = useState(false);
  const [deletingName, setDeletingName] = useState<string | null>(null);
  const [downloadingName, setDownloadingName] = useState<string | null>(null);
  const [restoring, setRestoring] = useState<Skill | null>(null);
  const proposed = dormantSkills(hook.skills);

  return {
    importing,
    deletingName,
    setDeletingName,
    downloadingName,
    restoring,
    setRestoring,
    proposed,
    handleImport: makeImportHandler({ t, hook, fileInputRef, setImporting }),
    handleDownload: makeDownloadHandler({ t, hook, setDownloadingName }),
    handleDelete: makeDeleteHandler({ t, hook, deletingName, setDeletingName, onDeleted }),
    handleToggle: makeToggleHandler({ t, hook }),
    handleDormant: makeDormantHandler({ t, hook, proposed }),
    handleRestore: makeRestoreHandler({ t, hook, setRestoring }),
  };
}

/**
 * The section's actions: import a file (primary), the library, a URL, the guide.
 *
 * They sit ABOVE the two folds rather than inside the user one: a `Disclosure`
 * unmounts its content while folded, and importing is what the reader does
 * when the list is still closed (or empty). `SectionToolbar` keeps the primary
 * labelled at every size and folds the rest into « ⋯ » on a phone.
 */
function SkillsToolbar(props: {
  t: Translator;
  importing: boolean;
  fileInputRef: React.RefObject<HTMLInputElement | null>;
  onImportFile: (e: React.ChangeEvent<HTMLInputElement>) => void;
  onShowGuide: () => void;
  onShowUrlImport: () => void;
  /** Opens the skill library — absent when this instance does not offer it. */
  onShowLibrary?: () => void;
}) {
  const { t, importing, fileInputRef, onImportFile, onShowGuide, onShowUrlImport } = props;
  const { onShowLibrary } = props;
  const secondary: ToolbarAction[] = [
    ...(onShowLibrary
      ? [
          {
            key: 'library',
            label: t('settings.skills.library.button'),
            icon: Library,
            onSelect: onShowLibrary,
          },
        ]
      : []),
    {
      key: 'url',
      label: t('settings.skills.url_import.button'),
      icon: Link2,
      onSelect: onShowUrlImport,
    },
    {
      key: 'guide',
      label: t('settings.skills.guide_button'),
      icon: BookOpen,
      onSelect: onShowGuide,
    },
  ];
  return (
    <>
      <input
        ref={fileInputRef}
        type="file"
        accept=".md,.zip"
        className="hidden"
        onChange={onImportFile}
        aria-label={t('settings.skills.import_button')}
      />
      <SectionToolbar
        primary={{
          key: 'import',
          label: t('settings.skills.import_button'),
          icon: Upload,
          onSelect: () => fileInputRef.current?.click(),
          loading: importing,
        }}
        secondary={secondary}
        menuLabel={t('common.more_actions')}
      />
    </>
  );
}

/**
 * One scope of the gallery (admin or the person's own), folded by default.
 *
 * The standard `Disclosure` of every settings panel: theme-coloured icon, the
 * EXACT count in the summary, closed on arrival — the panel stays an index.
 */
function ScopeDisclosure(props: {
  icon: LucideIcon;
  title: string;
  skills: Skill[];
  lng: Language;
  t: Translator;
  onOpenSkill: (skill: Skill) => void;
  onToggle: (skill: Skill) => void;
  toggling: boolean;
  onShare?: (skill: Skill) => void;
  dormantAfterDays?: number;
}) {
  const { icon, title, skills, lng, t, onOpenSkill, onToggle, toggling } = props;
  return (
    <Disclosure surface="nested" icon={icon} title={title} badge={skills.length}>
      {skills.length === 0 ? (
        <EmptyState description={t('settings.skills.empty')} />
      ) : (
        <SkillGallery
          skills={skills}
          lng={lng}
          t={t}
          onOpen={onOpenSkill}
          onToggle={onToggle}
          toggling={toggling}
          onShare={props.onShare}
          dormantAfterDays={props.dormantAfterDays}
        />
      )}
    </Disclosure>
  );
}

/**
 * The confirmation a deletion asks first. While one runs its confirm says so and
 * refuses another: never `disabled`, which would throw the keyboard to `<body>`.
 */
function SkillDeleteConfirm(props: {
  /** The skill to delete; null keeps the dialog closed. */
  name: string | null;
  t: Translator;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const { name, t, busy, onCancel, onConfirm } = props;
  return (
    <AlertDialog open={name !== null} onOpenChange={open => !open && onCancel()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t('settings.skills.delete_confirm_title')}</AlertDialogTitle>
          <AlertDialogDescription>
            {t('settings.skills.delete_confirm_description', { name: name ?? '' })}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction
            aria-disabled={busy || undefined}
            onClick={event => {
              if (busy) {
                event.preventDefault();
                return;
              }
              onConfirm();
            }}
            variant="destructive"
          >
            {t('common.delete')}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

export function SkillsSettings({ lng }: SkillsSettingsProps) {
  const { t } = useTranslation(lng);
  const hook = useSkills();
  const sharing = useCapabilitySharing(hook.ownerId);
  const { skills, loading, error, refetch, importFromUrl, importingFromUrl, deleting, toggling } =
    hook;
  // ADR-225 arbitrage F: skills installed by a plugin leave through the
  // plugin uninstall — the delete guard below needs to know which ones.
  const { plugins } = usePlugins();
  const pluginOwnedSkills = useMemo(
    () => new Set(plugins.flatMap(plugin => plugin.skill_names)),
    [plugins]
  );
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [showGuide, setShowGuide] = useState(false);
  const [showUrlImport, setShowUrlImport] = useState(false);
  // The skill library (ADR-327): open on a tab, or closed.
  const { config } = useAppConfig();
  const libraryOffered = skillLibraryAvailable(config);
  const sharingEnabled = sharing.enabled;
  const shareSkill = sharingEnabled
    ? (skill: Skill) => {
        if (skill.skill_id)
          sharing.share({
            kind: 'skill',
            id: skill.skill_id,
            name: skill.name,
            blockedRecipientIds: blockedRecipients(skill.shared_with),
          });
      }
    : undefined;
  const [libraryTab, setLibraryTab] = useState<LibraryTab | null>(null);
  const [selected, setSelected] = useState<Skill | null>(null);

  const {
    importing,
    deletingName,
    setDeletingName,
    downloadingName,
    restoring,
    setRestoring,
    proposed,
    handleImport,
    handleDownload,
    handleDelete,
    handleToggle,
    handleDormant,
    handleRestore,
  } = useSkillsActions({
    t,
    hook,
    fileInputRef,
    // The sheet of another skill opened meanwhile stays open.
    onDeleted: name => setSelected(current => (current?.name === name ? null : current)),
  });

  const adminSkills = skills.filter(s => s.scope === 'admin');
  const userSkills = skills.filter(s => s.scope === 'user');
  // The modal mirrors live hook data (a toggle updates the open sheet).
  const selectedLive = selected ? (skills.find(s => s.name === selected.name) ?? null) : null;

  return (
    <SettingsSection
      value="skills"
      title={t('settings.skills.title')}
      description={t('settings.skills.description')}
      icon={Blocks}
    >
      {loading && (
        <div className="flex justify-center py-8">
          <LoadingSpinner className="h-6 w-6" />
        </div>
      )}

      {!loading && error && (
        <div className="flex items-center gap-3 py-4">
          <p className="text-sm text-muted-foreground">{t('settings.skills.load_error')}</p>
          <button
            type="button"
            onClick={() => refetch()}
            className="text-sm text-primary hover:underline"
          >
            {t('common.retry')}
          </button>
        </div>
      )}

      {!loading && !error && (
        <div className="space-y-3">
          <SkillsToolbar
            t={t}
            importing={importing}
            fileInputRef={fileInputRef}
            onImportFile={handleImport}
            onShowGuide={() => setShowGuide(true)}
            onShowUrlImport={() => setShowUrlImport(true)}
            onShowLibrary={libraryOffered ? () => setLibraryTab('search') : undefined}
          />
          {/* Above the folds: a proposal is read before any list is opened. */}
          <DormantSkillsNotice
            skills={proposed}
            days={hook.dormantAfterDays}
            t={t}
            busy={hook.settlingDormant}
            onDecide={handleDormant}
          />
          {adminSkills.length > 0 && (
            <ScopeDisclosure
              icon={ShieldCheck}
              title={t('settings.skills.admin_section_title')}
              skills={adminSkills}
              lng={lng}
              t={t}
              onOpenSkill={setSelected}
              onToggle={handleToggle}
              toggling={toggling}
              onShare={shareSkill}
              dormantAfterDays={hook.dormantAfterDays}
            />
          )}
          <ScopeDisclosure
            icon={UserRound}
            title={t('settings.skills.user_section_title')}
            skills={userSkills}
            lng={lng}
            t={t}
            onOpenSkill={setSelected}
            onToggle={handleToggle}
            toggling={toggling}
            onShare={shareSkill}
            dormantAfterDays={hook.dormantAfterDays}
          />
        </div>
      )}

      <SkillGuideModal lng={lng} open={showGuide} onOpenChange={setShowGuide} />
      <ImportFromUrlDialog
        open={showUrlImport}
        t={t}
        onOpenChange={setShowUrlImport}
        onImport={importFromUrl}
        importing={importingFromUrl}
      />
      {libraryTab !== null && (
        <SkillLibraryDialog
          lng={lng}
          initialTab={libraryTab}
          onOpenChange={open => !open && setLibraryTab(null)}
          onChanged={() => void refetch()}
        />
      )}

      <SkillDetailModal
        skill={selectedLive}
        lng={lng}
        t={t}
        onOpenChange={open => !open && setSelected(null)}
        onToggle={handleToggle}
        onDownload={handleDownload}
        onDelete={skill => {
          // Guard, not a disabled attribute: explains where to go and never
          // drops keyboard focus (ADR-225 arbitrage F).
          if (pluginOwnedSkills.has(skill.name)) {
            toast.info(t('settings.plugins.component_locked', { name: skill.name }));
            return;
          }
          setDeletingName(skill.name);
        }}
        downloading={downloadingName === selectedLive?.name}
        toggling={toggling}
        keysOffered={capabilityAvailable(config, 'skills')}
        onOpenLibrary={
          libraryOffered
            ? () => {
                setSelected(null);
                setLibraryTab('installed');
              }
            : undefined
        }
        onRestore={setRestoring}
      />
      <SkillRestoreDialog
        skill={restoring}
        lng={lng}
        t={t}
        busy={hook.restoringPrevious}
        onCancel={() => setRestoring(null)}
        onConfirm={handleRestore}
      />

      <SkillDeleteConfirm
        name={deletingName}
        t={t}
        busy={deleting}
        onCancel={() => setDeletingName(null)}
        onConfirm={() => void handleDelete()}
      />
      <CapabilitySharingDialog sharing={sharing} ownerId={hook.ownerId} enabled={sharingEnabled} />
    </SettingsSection>
  );
}
