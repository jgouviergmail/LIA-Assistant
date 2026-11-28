import { useCallback, useEffect, useRef } from 'react';

import { apiEndpointUrl } from '@/lib/api-client';
import { useApplicationAccountQuery } from './useApplicationAccountQuery';
import { useApplicationResourceSync } from './useApplicationResourceSync';
import { useApiMutation } from './useApiMutation';
import { useResourceRevision } from '@/stores/revisionStore';

/** How a skill's content arrived (ADR-327). */
export type SkillProvenance = 'system' | 'authored' | 'url' | 'plugin' | 'library' | 'peer';

const THIRD_PARTY: ReadonlySet<string> = new Set<SkillProvenance>(['url', 'plugin', 'library']);

/**
 * Whether a skill was written outside LIA (an address, a plugin, a library):
 * it runs isolated, draws no image or web content, and says so in the gallery.
 */
export function isThirdPartySkill(skill: Pick<Skill, 'provenance' | 'is_third_party'>): boolean {
  return skill.is_third_party ?? THIRD_PARTY.has(skill.provenance ?? '');
}

/**
 * Skill from the API (L1 safe subset — no instructions).
 */
export interface Skill {
  name: string;
  description: string;
  /** Localized descriptions keyed by language code (fr, en, es, de, it, zh). null if not yet translated. */
  descriptions: Record<string, string> | null;
  scope: 'admin' | 'user';
  category: string | null;
  priority: number;
  always_loaded: boolean;
  has_scripts: boolean;
  has_plan_template: boolean;
  /** Per-user toggle (personal preference). */
  enabled_for_user: boolean;
  /** System-level toggle (admin only). True = available to users, false = hidden. */
  admin_enabled?: boolean;
  /** Multi-turn dialogue skill (ADR-118) — surfaces as a slash command (A4). */
  dialogue?: boolean;
  /**
   * Declared output channels (UXR Lot 10, B12) — frontmatter `outputs:`.
   * null ⇒ the gallery shows the "text" default with a "declared by the
   * skill" tooltip.
   */
  outputs?: string[] | null;
  /** The skill's id (ADR-327) — what the library's update routes name. */
  skill_id?: string | null;
  /** How its content arrived (ADR-327); absent from an older API. */
  provenance?: SkillProvenance | null;
  is_third_party?: boolean;
  shared_origin?: import('@/lib/capability-sharing').CapabilityOrigin | null;
  /** Sender side: the connections this item was shared with (newest share each). */
  shared_with?: import('@/lib/capability-sharing').CapabilityShare[];
  /** Runs that used it since `counted_since` (lot 14); absent from an older API. */
  use_count?: number;
  last_used_at?: string | null;
  /** When counting began: nothing before it was counted. */
  counted_since?: string;
  /** On, observable, and unused for `dormant_after_days`: proposed for switching off. */
  dormant?: boolean;
  /** When the version its last replacement replaced was put aside — restorable. */
  previous_version_at?: string | null;
}

/** The person's answer to the unused-skills proposal (lot 14). */
export type DormantDecision = 'switch_off' | 'keep';

/**
 * API list response shape.
 */
export interface SkillListResponse {
  skills: Skill[];
  total: number;
  /** `SKILLS_DORMANT_AFTER_DAYS`, published beside the list (lot 14). */
  dormant_after_days?: number;
}

/**
 * Reload response shape.
 */
interface SkillReloadResponse {
  count: number;
}

/**
 * Toggle response shape (per-user preference).
 */
interface SkillToggleResponse {
  skill_name: string;
  enabled_for_user: boolean;
}

/**
 * Admin system-toggle response shape.
 */
interface AdminSystemToggleResponse {
  skill_name: string;
  admin_enabled: boolean;
}

const ENDPOINT = '/skills';

/**
 * URL of a skill's gallery preview image (UXR Lot 10, B12) — the backend
 * serves only `assets/preview.png`, 404 when the skill bundles none.
 */
export function skillPreviewUrl(skillName: string): string {
  return apiEndpointUrl(`${ENDPOINT}/${encodeURIComponent(skillName)}/preview`);
}

/**
 * Hook for skills CRUD operations.
 *
 * @param adminView - If true, fetches from /skills/admin/list (all system skills
 *   with admin_enabled flag). Used by AdminSkillsSection only.
 * @param enabled - Whether the instance offers the skills now. Their router
 *   refuses every route under the operator's switch (ADR-280): a caller that
 *   mounts outside the settings index — the chat composer — says so, and
 *   nothing is asked.
 */
export function useSkills(adminView = false, enabled = true) {
  const revision = useResourceRevision('skills');
  const listEndpoint = adminView ? `${ENDPOINT}/admin/list` : ENDPOINT;
  const {
    data: listData,
    loading,
    refreshing,
    error,
    refetch,
    setData,
    ownerId,
  } = useApplicationAccountQuery<SkillListResponse>(listEndpoint, 'Skills', enabled);
  useApplicationResourceSync(ownerId, 'skills', refetch);
  // Library/chat installations publish the existing revision as well.
  const seenRevision = useRef(revision);
  useEffect(() => {
    if (seenRevision.current === revision) return;
    seenRevision.current = revision;
    void refetch().catch(() => undefined);
  }, [revision, refetch]);

  const skills = listData?.skills ?? [];
  const total = listData?.total ?? 0;
  const dormantAfterDays = listData?.dormant_after_days;

  // Mutations
  const deleteMutation = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: 'Skills',
  });

  const reloadMutation = useApiMutation<void, SkillReloadResponse>({
    method: 'POST',
    componentName: 'Skills',
  });

  const toggleMutation = useApiMutation<void, SkillToggleResponse>({
    method: 'PATCH',
    componentName: 'Skills',
  });

  const adminSystemToggleMutation = useApiMutation<void, AdminSystemToggleResponse>({
    method: 'PATCH',
    componentName: 'Skills',
  });

  /**
   * Import a skill via FormData upload.
   * Uses credentialed multipart fetch; the browser supplies the content-type boundary.
   */
  const uploadSkill = useCallback(
    async (file: File, endpoint: string): Promise<Skill | undefined> => {
      const formData = new FormData();
      formData.append('file', file);

      const response = await fetch(apiEndpointUrl(endpoint), {
        method: 'POST',
        credentials: 'include',
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => null);
        throw new Error(errorData?.detail || `Import failed (${response.status})`);
      }

      const result: Skill = await response.json();

      // Optimistic: add or replace in list (handles re-import of same name)
      setData(prev => {
        if (!prev) return prev;
        const existing = prev.skills.some(s => s.name === result.name);
        return {
          skills: existing
            ? prev.skills.map(s => (s.name === result.name ? result : s))
            : [...prev.skills, result],
          total: existing ? prev.total : prev.total + 1,
        };
      });

      return result;
    },
    [setData]
  );

  /** Import a SKILL.md or .zip to the user's skill directory. */
  const importSkill = useCallback(
    (file: File) => uploadSkill(file, `${ENDPOINT}/import`),
    [uploadSkill]
  );

  /** Import a SKILL.md or .zip to the system (admin) skill directory. */
  const importAdminSkill = useCallback(
    (file: File) => uploadSkill(file, `${ENDPOINT}/admin/import`),
    [uploadSkill]
  );

  const importFromUrlMutation = useApiMutation<{ url: string }, Skill>({
    method: 'POST',
    componentName: 'Skills',
  });

  /**
   * Import a user skill from an https URL (UXR Lot 10, B12). The backend
   * refuses non-https, private targets, redirects and oversized bodies with
   * stable `url_*` detail prefixes surfaced in the thrown error message.
   */
  const importFromUrl = useCallback(
    async (url: string): Promise<Skill | undefined> => {
      const result = await importFromUrlMutation.mutate(`${ENDPOINT}/import-from-url`, { url });
      if (result) {
        setData(prev => {
          if (!prev) return prev;
          const existing = prev.skills.some(s => s.name === result.name);
          return {
            skills: existing
              ? prev.skills.map(s => (s.name === result.name ? result : s))
              : [...prev.skills, result],
            total: existing ? prev.total : prev.total + 1,
          };
        });
      }
      return result;
    },
    [importFromUrlMutation, setData]
  );

  const deleteSkill = useCallback(
    async (skillName: string) => {
      await deleteMutation.mutate(`${ENDPOINT}/${skillName}`);
      // Optimistic: remove from list
      setData(prev => {
        if (!prev) return prev;
        return {
          skills: prev.skills.filter(s => s.name !== skillName),
          total: prev.total - 1,
        };
      });
    },
    [deleteMutation, setData]
  );

  const toggleSkill = useCallback(
    async (skillName: string) => {
      const result = await toggleMutation.mutate(`${ENDPOINT}/${skillName}/toggle`);
      if (result) {
        // Optimistic: update enabled_for_user (personal preference)
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            skills: prev.skills.map(s =>
              s.name === skillName ? { ...s, enabled_for_user: result.enabled_for_user } : s
            ),
          };
        });
      }
      return result;
    },
    [toggleMutation, setData]
  );

  /** System-level toggle for admin skills (superuser only). */
  const adminSystemToggleSkill = useCallback(
    async (skillName: string) => {
      const result = await adminSystemToggleMutation.mutate(
        `${ENDPOINT}/admin/${skillName}/system-toggle`
      );
      if (result) {
        // Optimistic: update admin_enabled (system-level toggle)
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            skills: prev.skills.map(s =>
              s.name === skillName ? { ...s, admin_enabled: result.admin_enabled } : s
            ),
          };
        });
      }
      return result;
    },
    [adminSystemToggleMutation, setData]
  );

  const reloadSkills = useCallback(async () => {
    const result = await reloadMutation.mutate(`${ENDPOINT}/reload`);
    if (result) {
      await refetch();
    }
    return result;
  }, [reloadMutation, refetch]);

  const translateMutation = useApiMutation<
    void,
    { skill_name: string; descriptions: Record<string, string> }
  >({
    method: 'POST',
    componentName: 'Skills',
  });

  const updateDescriptionMutation = useApiMutation<
    { description: string; source_language: string },
    { skill_name: string; descriptions: Record<string, string> }
  >({
    method: 'PATCH',
    componentName: 'Skills',
  });

  const deleteAdminMutation = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: 'Skills',
  });

  const translateSkillDescription = useCallback(
    async (skillName: string) => {
      const result = await translateMutation.mutate(
        `${ENDPOINT}/admin/${skillName}/translate-description`
      );
      if (result) {
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            skills: prev.skills.map(s =>
              s.name === skillName ? { ...s, descriptions: result.descriptions } : s
            ),
          };
        });
      }
      return result;
    },
    [translateMutation, setData]
  );

  /** Update admin skill description (any language) → auto-translate → reload. */
  const updateAdminSkillDescription = useCallback(
    async (skillName: string, description: string, sourceLang: string) => {
      const result = await updateDescriptionMutation.mutate(
        `${ENDPOINT}/admin/${skillName}/description`,
        { description, source_language: sourceLang }
      );
      if (result) {
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            skills: prev.skills.map(s =>
              s.name === skillName ? { ...s, descriptions: result.descriptions } : s
            ),
          };
        });
      }
      return result;
    },
    [updateDescriptionMutation, setData]
  );

  /** Download any accessible skill as a zip archive (browser download). */
  const downloadSkill = useCallback(async (skillName: string, isAdmin = false) => {
    const endpoint = apiEndpointUrl(
      isAdmin ? `${ENDPOINT}/admin/${skillName}/download` : `${ENDPOINT}/${skillName}/download`
    );

    const response = await fetch(endpoint, { credentials: 'include' });
    if (!response.ok) {
      throw new Error(`Download failed (${response.status})`);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${skillName}.zip`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, []);

  /** Delete an admin (system) skill — superuser only. */
  const deleteAdminSkill = useCallback(
    async (skillName: string) => {
      await deleteAdminMutation.mutate(`${ENDPOINT}/admin/${skillName}`);
      setData(prev => {
        if (!prev) return prev;
        return {
          skills: prev.skills.filter(s => s.name !== skillName),
          total: prev.total - 1,
        };
      });
    },
    [deleteAdminMutation, setData]
  );

  // Lot 14 — declared after every older mutation (their order is what tests mock).
  const restorePreviousMutation = useApiMutation<void, Skill>({
    method: 'POST',
    componentName: 'Skills',
  });

  const dormantDecisionMutation = useApiMutation<
    { skill_ids: string[]; decision: DormantDecision },
    { decision: DormantDecision; settled: string[] }
  >({
    method: 'POST',
    componentName: 'Skills',
  });

  /**
   * Put back the version the last replacement of the person's own skill
   * replaced. The answer is the restored skill; its use and its new way back
   * (the replaced version, restorable in turn) come from a fresh read — taken
   * after a refusal too, so a way back that vanished leaves the screen.
   */
  const restorePreviousSkill = useCallback(
    async (skillName: string) => {
      try {
        return await restorePreviousMutation.mutate(
          `${ENDPOINT}/${encodeURIComponent(skillName)}/restore-previous`
        );
      } finally {
        await refetch().catch(() => undefined);
      }
    },
    [restorePreviousMutation, refetch]
  );

  /**
   * Answer the unused-skills proposal for the skills it showed. The server
   * settles only those still dormant: the screen follows its answer. A skill
   * it left as it was changed since the screen was drawn (used, switched off,
   * deleted): a fresh read says what it is now, so it is not proposed again.
   */
  const settleDormant = useCallback(
    async (skillIds: string[], decision: DormantDecision) => {
      const result = await dormantDecisionMutation.mutate(`${ENDPOINT}/dormant-decision`, {
        skill_ids: skillIds,
        decision,
      });
      if (result) {
        const settled = new Set(result.settled);
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            skills: prev.skills.map(s =>
              settled.has(s.name)
                ? {
                    ...s,
                    dormant: false,
                    enabled_for_user: decision === 'switch_off' ? false : s.enabled_for_user,
                  }
                : s
            ),
          };
        });
        if (result.settled.length < skillIds.length) {
          await refetch().catch(() => undefined);
        }
      }
      return result;
    },
    [dormantDecisionMutation, setData, refetch]
  );

  return {
    // Data
    ownerId,
    skills,
    total,
    dormantAfterDays,
    loading,
    /** A re-read while the list, or its failure, stays on screen (a retry included). */
    refreshing,
    error,
    refetch,

    // Mutations
    importSkill,
    importAdminSkill,
    importFromUrl,
    deleteSkill,
    deleteAdminSkill,
    toggleSkill,
    adminSystemToggleSkill,
    reloadSkills,
    translateSkillDescription,
    updateAdminSkillDescription,
    downloadSkill,
    restorePreviousSkill,
    settleDormant,

    // Mutation states
    importingFromUrl: importFromUrlMutation.loading,
    deleting: deleteMutation.loading,
    deletingAdmin: deleteAdminMutation.loading,
    toggling: toggleMutation.loading,
    togglingSystem: adminSystemToggleMutation.loading,
    reloading: reloadMutation.loading,
    translating: translateMutation.loading,
    updatingDescription: updateDescriptionMutation.loading,
    restoringPrevious: restorePreviousMutation.loading,
    settlingDormant: dormantDecisionMutation.loading,
  };
}
