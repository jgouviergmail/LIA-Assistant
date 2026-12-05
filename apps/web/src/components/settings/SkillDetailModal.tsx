'use client';

/**
 * SkillDetailModal — gallery detail sheet (UXR Lot 10, B12).
 *
 * Opens from a gallery card. Shows the bundled preview image (only
 * `assets/preview.png` is ever served — broken/missing falls back to an
 * icon), the localized description, declared output channels (`outputs`
 * frontmatter; null ⇒ the "text" default, labeled as undeclared), and the
 * provenance note for every NON-admin skill: a skill the person wrote runs
 * with their connectors (they must trust what they imported), one written
 * elsewhere runs isolated (ADR-327) and a library skill offers its update.
 * Its life (lot 14): how often it was used since counting began, and — when
 * its last replacement kept the version it replaced — the way back to it.
 * Its keys (ADR-327 amendment 2026-12-04): what a command of the skill needs to
 * call a service, typed here and never shown again.
 * Actions (download, per-user toggle, delete for user skills) live here.
 */

import { useState } from 'react';
import { AlertTriangle, Blocks, Download, Library, ShieldAlert, Trash2, Undo2 } from '@/lib/icons';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { SkillKeysPanel } from '@/components/settings/skill-keys/SkillKeysPanel';
import { isThirdPartySkill, skillPreviewUrl, type Skill } from '@/hooks/useSkills';
import type { Language } from '@/i18n/settings';
import { skillLifeDay, skillUsageLine, type SkillLifeTranslator } from '@/lib/skill-life';
import { skillTraitTone } from '@/lib/status-tone';

/** Translator shape shared with SkillsSettings (react-i18next `t`, numeric `count` included). */
export type SkillsTranslator = SkillLifeTranslator;

/**
 * How often the skill was used, and its way back to the version its last
 * replacement put aside — drawn only when there is something to say.
 */
function SkillLife({
  skill,
  lng,
  t,
  onRestore,
}: {
  skill: Skill;
  lng: Language;
  t: SkillsTranslator;
  onRestore?: (skill: Skill) => void;
}) {
  const usage = skillUsageLine(skill, t, lng);
  const previous = onRestore ? skill.previous_version_at : null;
  if (!usage && !previous) return null;
  return (
    <div className="space-y-2 text-sm">
      {usage && <p className="text-muted-foreground">{usage}</p>}
      {previous && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">
            {t('settings.skills.previous.replaced_on', { date: skillLifeDay(previous, lng) })}
          </span>
          <Button
            variant="outline"
            size="sm"
            className="gap-1.5"
            onClick={() => onRestore?.(skill)}
          >
            <Undo2 className="h-4 w-4" aria-hidden />
            {t('settings.skills.previous.restore')}
          </Button>
        </div>
      )}
    </div>
  );
}

/**
 * What a skill may do here, by where it came from — and, for a library skill,
 * the way to its updates. Every non-admin skill says it.
 */
function SkillOrigin({
  skill,
  t,
  onOpenLibrary,
}: {
  skill: Skill;
  t: SkillsTranslator;
  onOpenLibrary?: () => void;
}) {
  const thirdParty = isThirdPartySkill(skill);
  return (
    <>
      {skill.scope !== 'admin' && !thirdParty && (
        <div className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs text-foreground">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden />
          <p>{t('settings.skills.gallery.provenance_warning')}</p>
        </div>
      )}
      {thirdParty && (
        <div className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs">
          <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-warning" aria-hidden />
          <p>{t('settings.skills.library.preview.third_party')}</p>
        </div>
      )}
      {skill.provenance === 'library' && onOpenLibrary && (
        <Button variant="outline" size="sm" className="gap-1.5 self-start" onClick={onOpenLibrary}>
          <Library className="h-4 w-4" aria-hidden />
          {t('settings.skills.library.check_update')}
        </Button>
      )}
    </>
  );
}

/** Channels shown in the modal: declared list, or the undeclared default. */
export function displayedChannels(skill: Pick<Skill, 'outputs'>): {
  channels: string[];
  declared: boolean;
} {
  return skill.outputs?.length
    ? { channels: skill.outputs, declared: true }
    : { channels: ['text'], declared: false };
}

export function SkillDetailModal({
  skill,
  lng,
  t,
  onOpenChange,
  onToggle,
  onDownload,
  onDelete,
  downloading,
  toggling,
  onOpenLibrary,
  onRestore,
  keysOffered,
}: {
  skill: Skill | null;
  lng: Language;
  t: SkillsTranslator;
  onOpenChange: (open: boolean) => void;
  onToggle: (skill: Skill) => void;
  onDownload: (skill: Skill) => void;
  onDelete: (skill: Skill) => void;
  downloading: boolean;
  toggling: boolean;
  /** Opens the library on its installed skills — offered for a library skill. */
  onOpenLibrary?: () => void;
  /** Asks to restore the previous version (lot 14) — offered when one was kept. */
  onRestore?: (skill: Skill) => void;
  /** Whether the instance offers the skills now: keeping a key is their act (ADR-280). */
  keysOffered: boolean;
}) {
  // Per-skill image failure — a name mismatch means a NEW skill was opened,
  // so the image retries naturally (no state-sync effect needed).
  const [previewFailedFor, setPreviewFailedFor] = useState<string | null>(null);

  if (!skill) return null;
  const isAdmin = skill.scope === 'admin';
  const previewFailed = previewFailedFor === skill.name;
  const { channels, declared } = displayedChannels(skill);
  const description =
    skill.descriptions?.[lng] ??
    (isAdmin
      ? t(`settings.skills.desc_${skill.name}`, { defaultValue: skill.description })
      : skill.description);

  return (
    <Dialog open onOpenChange={onOpenChange}>
      {/* Bounded and scrolling: with its keys the sheet outgrows a phone's screen. */}
      <DialogContent className="max-h-[85dvh] max-w-lg overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 flex-wrap">
            <span className="truncate">{skill.name}</span>
            {skill.category && (
              <Badge variant={skillTraitTone('category')} className="text-xs">
                {skill.category}
              </Badge>
            )}
          </DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>

        {/* Preview — only assets/preview.png is served; fallback icon. */}
        {previewFailed ? (
          <div
            className="flex h-32 items-center justify-center rounded-lg border border-border bg-muted/20"
            data-testid="skill-preview-fallback"
          >
            <Blocks className="h-10 w-10 text-muted-foreground/40" aria-hidden />
          </div>
        ) : (
          // eslint-disable-next-line @next/next/no-img-element -- API-served image, next/image cannot proxy credentials
          <img
            src={skillPreviewUrl(skill.name)}
            alt={t('settings.skills.gallery.preview_alt', { name: skill.name })}
            className="max-h-48 w-full rounded-md border border-border object-contain bg-muted/10"
            crossOrigin="use-credentials"
            onError={() => setPreviewFailedFor(skill.name)}
          />
        )}

        {/* Declared output channels */}
        <div className="flex items-center gap-2 flex-wrap text-sm">
          <span className="text-muted-foreground">{t('settings.skills.gallery.channels')}</span>
          {channels.map(channel => (
            <Badge key={channel} variant={skillTraitTone('channel')} className="text-xs">
              {t(`settings.skills.gallery.channel_${channel}`, { defaultValue: channel })}
            </Badge>
          ))}
          {!declared && (
            <span className="text-xs text-muted-foreground italic">
              {t('settings.skills.gallery.channels_undeclared')}
            </span>
          )}
        </div>

        <SkillLife skill={skill} lng={lng} t={t} onRestore={onRestore} />

        <SkillOrigin skill={skill} t={t} onOpenLibrary={onOpenLibrary} />

        {/* The keys a command of this skill reads — the person's own, also for a
            system skill everybody shares. */}
        {skill.skill_id && (
          <SkillKeysPanel
            scope={{ kind: 'skill', id: skill.skill_id }}
            t={t}
            offered={keysOffered}
          />
        )}

        <div className="flex items-center justify-between gap-2 pt-2 border-t border-border">
          <div className="flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon"
              onClick={() => onDownload(skill)}
              disabled={downloading}
              aria-label={t('settings.skills.download_button')}
            >
              {downloading ? (
                <LoadingSpinner className="h-4 w-4" />
              ) : (
                <Download className="h-4 w-4" />
              )}
            </Button>
            {!isAdmin && (
              <Button
                variant="ghost"
                size="icon"
                onClick={() => onDelete(skill)}
                aria-label={t('settings.skills.delete_button')}
              >
                <Trash2 className="h-4 w-4 text-destructive" />
              </Button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <span className="text-sm text-muted-foreground">
              {t('settings.skills.gallery.enabled_label')}
            </span>
            <Switch
              checked={skill.enabled_for_user}
              onCheckedChange={() => onToggle(skill)}
              busy={toggling}
              aria-label={t('settings.skills.toggle_skill', { name: skill.name })}
            />
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
