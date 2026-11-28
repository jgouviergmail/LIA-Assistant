'use client';

/**
 * SkillGallery — card grid for one skill scope (UXR Lot 10, B12).
 *
 * Each card is a real `<button>` opening the detail modal; the per-user
 * toggle stays inline as a SIBLING control (never nested inside the button —
 * a11y invariant). Badges surface category and capability hints at a glance;
 * a line says how often the skill was used, and a grey badge marks one that
 * sleeps (lot 14).
 */

import { Badge } from '@/components/ui/badge';
import { Switch } from '@/components/ui/switch';
import { isThirdPartySkill, type Skill } from '@/hooks/useSkills';
import type { SkillsTranslator } from '@/components/settings/SkillDetailModal';
import type { Language } from '@/i18n/settings';
import { skillUsageLine } from '@/lib/skill-life';
import { skillTraitTone } from '@/lib/status-tone';
import { Send } from '@/lib/icons';
import { RowActions } from '@/components/ui/row-actions';
import { CapabilityProvenance } from '@/components/peers/CapabilityProvenance';

function CardBadges({
  skill,
  t,
  dormantAfterDays,
}: {
  skill: Skill;
  t: SkillsTranslator;
  dormantAfterDays?: number;
}) {
  return (
    <>
      {/* Toned by TYPE through `skillTraitTone` (ADR-207): identity in the
          theme's primary, the permanent context cost in amber, plain
          capabilities neutral. These same labels had already drifted between
          this gallery and the admin section. */}
      {skill.category && (
        <Badge variant={skillTraitTone('category')} className="text-xs">
          {skill.category}
        </Badge>
      )}
      {skill.always_loaded && (
        <Badge variant={skillTraitTone('always_loaded')} className="shrink-0 text-xs">
          {t('settings.skills.always_loaded')}
        </Badge>
      )}
      {skill.has_scripts && (
        <Badge variant={skillTraitTone('has_scripts')} className="shrink-0 text-xs">
          {t('settings.skills.has_scripts')}
        </Badge>
      )}
      {skill.dialogue && (
        <Badge variant={skillTraitTone('dialogue')} className="shrink-0 text-xs">
          {t('settings.skills.gallery.dialogue_badge')}
        </Badge>
      )}
      {isThirdPartySkill(skill) && (
        <Badge variant={skillTraitTone('third_party')} className="shrink-0 text-xs">
          {t(`settings.skills.gallery.origin_${skill.provenance}`)}
        </Badge>
      )}
      {skill.dormant && dormantAfterDays !== undefined && (
        <Badge variant={skillTraitTone('dormant')} className="shrink-0 text-xs">
          {t('settings.skills.usage.dormant_badge', { days: dormantAfterDays })}
        </Badge>
      )}
    </>
  );
}

/**
 * The card's foot, under its rule: where the skill came from and whom it went
 * to (owner request 2026-10-24), then its share action. Drawn only when it
 * holds one of them; `mt-auto` lines the rules up across a grid row.
 */
function SkillCardFooter({
  skill,
  lng,
  t,
  onShare,
}: {
  skill: Skill;
  lng: Language;
  t: SkillsTranslator;
  onShare?: (skill: Skill) => void;
}) {
  const shareable = Boolean(onShare && skill.scope === 'user' && skill.skill_id);
  const provenance = Boolean(skill.shared_origin) || Boolean(skill.shared_with?.length);
  if (!shareable && !provenance) return null;
  return (
    <div className="mt-auto space-y-2 border-t pt-2">
      <CapabilityProvenance origin={skill.shared_origin} sharedWith={skill.shared_with} lng={lng} />
      {shareable && (
        <RowActions
          className="justify-end"
          actions={[
            {
              key: 'share',
              label: t('settings.capability_share.action', { name: skill.name }),
              icon: Send,
              onSelect: () => onShare?.(skill),
            },
          ]}
          menuLabel={t('common.actions_for', { name: skill.name })}
        />
      )}
    </div>
  );
}

/** How often the skill was used since counting began (lot 14). */
function SkillUsage({ skill, lng, t }: { skill: Skill; lng: Language; t: SkillsTranslator }) {
  const usage = skillUsageLine(skill, t, lng);
  if (!usage) return null;
  return <span className="mt-1 block text-xs text-muted-foreground">{usage}</span>;
}

export function SkillGallery({
  skills,
  lng,
  t,
  onOpen,
  onToggle,
  toggling,
  onShare,
  dormantAfterDays,
}: {
  skills: Skill[];
  lng: Language;
  t: SkillsTranslator;
  onOpen: (skill: Skill) => void;
  onToggle: (skill: Skill) => void;
  toggling: boolean;
  onShare?: (skill: Skill) => void;
  /** `SKILLS_DORMANT_AFTER_DAYS`, worded on a dormant card's badge (lot 14). */
  dormantAfterDays?: number;
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {skills.map(skill => {
        const isAdmin = skill.scope === 'admin';
        const description =
          skill.descriptions?.[lng] ??
          (isAdmin
            ? t(`settings.skills.desc_${skill.name}`, { defaultValue: skill.description })
            : skill.description);
        return (
          // The MCP server card's frame: the content, then its actions under a
          // rule (owner request 2026-10-21). The card ground on the nested
          // fold's background — a system skill is told by its fold, not by a
          // fainter card.
          <div
            key={skill.name}
            className="flex h-full min-w-0 flex-col gap-2 rounded-surface border bg-card p-3"
          >
            <div className="flex items-start gap-2">
              <button
                type="button"
                onClick={() => onOpen(skill)}
                aria-label={t('settings.skills.gallery.open_details', { name: skill.name })}
                className="min-w-0 flex-1 text-left rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span className="flex items-center gap-2 flex-wrap">
                  <span className="font-medium text-sm truncate">{skill.name}</span>
                  <CardBadges skill={skill} t={t} dormantAfterDays={dormantAfterDays} />
                </span>
                <span className="mt-1 block text-xs text-muted-foreground line-clamp-2">
                  {description}
                </span>
                <SkillUsage skill={skill} lng={lng} t={t} />
              </button>
              <Switch
                checked={skill.enabled_for_user}
                onCheckedChange={() => onToggle(skill)}
                busy={toggling}
                aria-label={t('settings.skills.toggle_skill', { name: skill.name })}
              />
            </div>
            <SkillCardFooter skill={skill} lng={lng} t={t} onShare={onShare} />
          </div>
        );
      })}
    </div>
  );
}
