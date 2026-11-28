'use client';

import { useEffectRequest } from '@/hooks/useEffectRequest';
import { usePressedButton } from '@/hooks/usePressedButton';

import { useState, useCallback, useTransition } from 'react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Switch } from '@/components/ui/switch';
import { TableSkeleton } from '@/components/ui/skeleton';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import {
  fetchPersonalitiesAdmin,
  createPersonality,
  updatePersonality,
  deletePersonality,
  translatePersonality,
} from '@/lib/api/personality';
import { PersonalityResponse, PersonalityCreate, PersonalityUpdate } from '@/types/personality';
import { Drama, GripVertical, Languages, Pencil, Plus, Star, Trash2 } from '@/lib/icons';
import { logger } from '@/lib/logger';
import { usePersonalityStore } from '@/stores/personalityStore';
import { useTranslation } from '@/i18n/client';
import { useConfirm } from '@/components/ui/use-confirm';
import { fallbackLng, languages } from '@/i18n/settings';
import { SettingsSection } from '@/components/settings/SettingsSection';
import type { BaseSettingsProps } from '@/types/settings';

export default function AdminPersonalitiesSection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const [personalities, setPersonalities] = useState<PersonalityResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [isPending, startTransition] = useTransition();
  // A row's act on its way says so on the button pressed; the others refuse, focusable.
  const rowAct = usePressedButton<string>(isPending);
  /**
   * Starts `work` as a transition; the promise settles once it is over, so a pressed act that
   * returns it is forgotten when the act ends, not when it starts.
   */
  const runTransition = (work: () => Promise<void>): Promise<void> =>
    new Promise(settle => {
      startTransition(async () => {
        try {
          await work();
        } finally {
          settle();
        }
      });
    });
  // W4b: replaces the native `confirm()` — an OS dialog whose buttons
  // ignore the app's language and theme, on irreversible admin actions.
  const { confirm, confirmDialog } = useConfirm();

  // Dialog state
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingPersonality, setEditingPersonality] = useState<PersonalityResponse | null>(null);

  // Original values for change detection (to avoid unnecessary updates and propagation)
  const [originalValues, setOriginalValues] = useState<{
    code: string;
    emoji: string;
    prompt_instruction: string;
    is_default: boolean;
    sort_order: number;
    title: string;
    description: string;
  } | null>(null);

  // Form state
  const [formData, setFormData] = useState<PersonalityCreate>({
    code: '',
    emoji: '',
    prompt_instruction: '',
    title: '',
    description: '',
    source_language: fallbackLng,
    is_default: false,
    sort_order: 0,
  });

  // The mount read and every re-read after a change share one generation
  // (`useEffectRequest`): a newer read aborts an older one at its transport.
  const fetchData = useCallback(
    async (signal: AbortSignal) => {
      setLoading(true);
      try {
        const data = await fetchPersonalitiesAdmin(signal);
        if (signal.aborted) return;
        setPersonalities(data.sort((a, b) => a.sort_order - b.sort_order));
      } catch (error) {
        if (signal.aborted) return;
        logger.error('personalities_fetch_failed', error instanceof Error ? error : undefined, {
          component: 'AdminPersonalitiesSection',
        });
        toast.error(t('settings.admin.personalities.errors.loading'));
      } finally {
        if (!signal.aborted) setLoading(false);
      }
    },
    [t]
  );

  const refreshPersonalities = useEffectRequest(fetchData);

  /**
   * Re-read this panel's list AND the catalogue users pick from.
   *
   * The header selector and the settings panel read a shared store that caches
   * for the session, so a style created or removed here would exist nowhere a
   * user can choose it until a full page reload. Deliberately not folded into
   * `fetchData`, which also runs on mount: that would double the requests of
   * every settings page load for a change that has not happened.
   */
  const reloadAfterChange = useCallback(async () => {
    await refreshPersonalities();
    await usePersonalityStore.getState().refetch();
  }, [refreshPersonalities]);

  const openCreateDialog = () => {
    setEditingPersonality(null);
    setOriginalValues(null);
    setFormData({
      code: '',
      emoji: '',
      prompt_instruction: '',
      title: '',
      description: '',
      source_language: fallbackLng,
      is_default: false,
      sort_order: personalities.length,
    });
    setDialogOpen(true);
  };

  const openEditDialog = (personality: PersonalityResponse) => {
    setEditingPersonality(personality);
    // Find French translation for title/description
    const frTranslation = personality.translations.find(t => t.language_code === fallbackLng);
    // Store ALL original values for change detection
    setOriginalValues({
      code: personality.code,
      emoji: personality.emoji,
      prompt_instruction: personality.prompt_instruction,
      is_default: personality.is_default,
      sort_order: personality.sort_order,
      title: frTranslation?.title || '',
      description: frTranslation?.description || '',
    });
    setFormData({
      code: personality.code,
      emoji: personality.emoji,
      prompt_instruction: personality.prompt_instruction,
      title: frTranslation?.title || '',
      description: frTranslation?.description || '',
      source_language: fallbackLng,
      is_default: personality.is_default,
      sort_order: personality.sort_order,
    });
    setDialogOpen(true);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    // The busy submit button cancels its own click, Enter's implicit one included: this
    // refuses a submit that reaches the form otherwise (`requestSubmit`, a script).
    if (isPending) return;

    startTransition(async () => {
      try {
        if (editingPersonality && originalValues) {
          // Detect what changed to send only modified fields (prevents concurrent edit issues)
          const codeChanged = formData.code !== originalValues.code;
          const emojiChanged = formData.emoji !== originalValues.emoji;
          const promptChanged = formData.prompt_instruction !== originalValues.prompt_instruction;
          const defaultChanged = formData.is_default !== originalValues.is_default;
          const orderChanged = formData.sort_order !== originalValues.sort_order;
          const titleChanged = formData.title !== originalValues.title;
          const descChanged = formData.description !== originalValues.description;

          // Build update data with ONLY changed fields
          const updateData: PersonalityUpdate = {
            ...(codeChanged ? { code: formData.code } : {}),
            ...(emojiChanged ? { emoji: formData.emoji } : {}),
            ...(promptChanged ? { prompt_instruction: formData.prompt_instruction } : {}),
            ...(defaultChanged ? { is_default: formData.is_default } : {}),
            ...(orderChanged ? { sort_order: formData.sort_order } : {}),
            // Include title/description only if changed (triggers propagation)
            ...(titleChanged ? { title: formData.title } : {}),
            ...(descChanged ? { description: formData.description } : {}),
            // Include source_language if title or description changed
            ...(titleChanged || descChanged ? { source_language: fallbackLng } : {}),
          };

          // Only call API if something changed
          if (Object.keys(updateData).length > 0) {
            await updatePersonality(editingPersonality.id, updateData);
            toast.success(t('settings.admin.personalities.success.updated'));
          }
        } else {
          // Create new personality
          await createPersonality(formData);
          toast.success(t('settings.admin.personalities.success.created'));
        }
        setDialogOpen(false);
        void reloadAfterChange();
      } catch (error) {
        logger.error('personality_save_failed', error instanceof Error ? error : undefined, {
          component: 'AdminPersonalitiesSection',
          action: 'save',
        });
        toast.error(
          error instanceof Error ? error.message : t('settings.admin.personalities.errors.save')
        );
      }
    });
  };

  const handleDelete = async (personality: PersonalityResponse) => {
    if (personality.is_default) {
      toast.error(t('settings.admin.personalities.errors.delete_default'));
      return;
    }

    const confirmed = await confirm({
      title: t('settings.admin.personalities.confirm.delete_title', { code: personality.code }),
      description: t('settings.admin.personalities.confirm.delete_message'),
    });

    if (!confirmed) return;

    await runTransition(async () => {
      try {
        await deletePersonality(personality.id);
        toast.success(t('settings.admin.personalities.success.deleted'));
        void reloadAfterChange();
      } catch (error) {
        logger.error('personality_delete_failed', error instanceof Error ? error : undefined, {
          component: 'AdminPersonalitiesSection',
          action: 'delete',
          personalityId: personality.id,
        });
        toast.error(
          error instanceof Error ? error.message : t('settings.admin.personalities.errors.delete')
        );
      }
    });
  };

  const handleToggleActive = (personality: PersonalityResponse) => {
    startTransition(async () => {
      try {
        await updatePersonality(personality.id, { is_active: !personality.is_active });
        toast.success(
          personality.is_active
            ? t('settings.admin.personalities.success.deactivated')
            : t('settings.admin.personalities.success.activated')
        );
        void reloadAfterChange();
      } catch (error) {
        logger.error('personality_toggle_failed', error instanceof Error ? error : undefined, {
          component: 'AdminPersonalitiesSection',
          action: 'toggle',
          personalityId: personality.id,
        });
        toast.error(t('settings.admin.personalities.errors.toggle'));
      }
    });
  };

  const handleTranslate = (personality: PersonalityResponse) =>
    runTransition(async () => {
      try {
        await translatePersonality(personality.id);
        toast.success(t('settings.admin.personalities.success.translated'));
        void reloadAfterChange();
      } catch (error) {
        logger.error('personality_translate_failed', error instanceof Error ? error : undefined, {
          component: 'AdminPersonalitiesSection',
          action: 'translate',
          personalityId: personality.id,
        });
        toast.error(
          error instanceof Error
            ? error.message
            : t('settings.admin.personalities.errors.translate')
        );
      }
    });

  const handleSetDefault = async (personality: PersonalityResponse) => {
    if (personality.is_default) return;

    await runTransition(async () => {
      try {
        await updatePersonality(personality.id, { is_default: true });
        toast.success(t('settings.admin.personalities.success.set_default'));
        void reloadAfterChange();
      } catch (error) {
        logger.error('personality_set_default_failed', error instanceof Error ? error : undefined, {
          component: 'AdminPersonalitiesSection',
          action: 'setDefault',
          personalityId: personality.id,
        });
        toast.error(t('settings.admin.personalities.errors.toggle'));
      }
    });
  };

  // Loading state
  if (loading && personalities.length === 0) {
    return (
      <SettingsSection
        value="admin-personalities"
        title={t('settings.admin.personalities.title')}
        description={t('settings.admin.personalities.description')}
        icon={Drama}
      >
        <TableSkeleton rows={5} />
      </SettingsSection>
    );
  }

  // Main content
  const content = (
    <>
      <div className="flex items-center justify-between mb-4">
        <Button onClick={openCreateDialog} size="sm" className="gap-2">
          <Plus className="h-4 w-4" />
          {t('settings.admin.personalities.new_personality')}
        </Button>
      </div>

      {/* Personalities Table — the first load has its skeleton above; a re-read
          after a change keeps the rows on screen and says it is busy, never a
          visible reload. */}
      <div
        className="overflow-x-auto rounded-lg border border-border"
        aria-busy={loading || undefined}
      >
        <table className="min-w-full divide-y divide-border" role="table">
          <thead className="bg-muted/50">
            <tr>
              <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider w-12">
                {t('settings.admin.personalities.table.order')}
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider">
                {t('settings.admin.personalities.table.personality')}
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider">
                {t('settings.admin.personalities.table.code')}
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider">
                {t('settings.admin.personalities.table.translations')}
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider">
                {t('settings.admin.personalities.table.status')}
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider">
                {t('settings.admin.personalities.table.actions')}
              </th>
            </tr>
          </thead>
          <tbody className="bg-background divide-y divide-border">
            {personalities.map(personality => {
              const frTranslation = personality.translations.find(
                t => t.language_code === fallbackLng
              );
              const translationCount = personality.translations.length;

              return (
                <tr
                  key={personality.id}
                  className={`transition-colors hover:bg-muted/30 ${isPending ? 'opacity-60' : ''}`}
                >
                  <td className="px-4 py-4 whitespace-nowrap text-sm text-muted-foreground">
                    <div className="flex items-center gap-1">
                      <GripVertical className="h-4 w-4" />
                      {personality.sort_order}
                    </div>
                  </td>
                  <td className="px-4 py-4 whitespace-nowrap">
                    {/* sr-only column label (F012): the cell's real text (the
                          personality title) is all expressions, which static
                          analysis cannot treat as a label; the header context
                          also helps linear screen-reader navigation. */}
                    <span className="sr-only">
                      {t('settings.admin.personalities.table.personality')}
                    </span>
                    <div className="flex items-center gap-3">
                      <span className="text-2xl">{personality.emoji}</span>
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium">
                            {frTranslation?.title || personality.code}
                          </span>
                          {personality.is_default && (
                            <Star className="h-4 w-4 text-amber-400 fill-amber-400" />
                          )}
                        </div>
                        <p className="text-xs text-muted-foreground line-clamp-1 max-w-xs">
                          {frTranslation?.description}
                        </p>
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-4 whitespace-nowrap text-sm font-mono text-muted-foreground">
                    {personality.code}
                  </td>
                  <td className="px-4 py-4 whitespace-nowrap">
                    <div className="flex items-center gap-2">
                      <span className="text-sm">
                        {translationCount}/{languages.length}
                      </span>
                      {translationCount < languages.length && (
                        <Button
                          variant="ghost"
                          size="sm"
                          {...rowAct(`translate:${personality.id}`, () =>
                            handleTranslate(personality)
                          )}
                          className="h-7 px-2"
                          title={t('settings.admin.personalities.tooltips.generate_translations')}
                        >
                          <Languages className="h-4 w-4" />
                        </Button>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-4 whitespace-nowrap">
                    <span
                      className={`px-2 inline-flex text-xs leading-5 font-semibold rounded-full ${
                        personality.is_active
                          ? 'bg-success/10 text-success border border-success/20'
                          : 'bg-secondary text-secondary-foreground border border-border'
                      }`}
                    >
                      {personality.is_active
                        ? t('settings.admin.personalities.status.active')
                        : t('settings.admin.personalities.status.inactive')}
                    </span>
                  </td>
                  <td className="px-4 py-4 whitespace-nowrap">
                    <div className="flex items-center gap-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        {...rowAct(`edit:${personality.id}`, () => {
                          openEditDialog(personality);
                          // It only opens the editor: no act of the row is on its way.
                          return false;
                        })}
                        className="h-8 w-8 p-0"
                        title={t('settings.admin.personalities.tooltips.edit')}
                      >
                        <Pencil className="h-4 w-4" />
                      </Button>
                      <div
                        className="inline-flex h-8 items-center px-2"
                        title={
                          personality.is_active
                            ? t('settings.admin.personalities.tooltips.deactivate')
                            : t('settings.admin.personalities.tooltips.activate')
                        }
                      >
                        <Switch
                          checked={personality.is_active}
                          onCheckedChange={() => handleToggleActive(personality)}
                          busy={isPending}
                          aria-label={
                            personality.is_active
                              ? t('settings.admin.personalities.tooltips.deactivate')
                              : t('settings.admin.personalities.tooltips.activate')
                          }
                        />
                      </div>
                      {!personality.is_default && (
                        <>
                          <Button
                            variant="ghost"
                            size="sm"
                            {...rowAct(`default:${personality.id}`, () =>
                              handleSetDefault(personality)
                            )}
                            className="h-8 w-8 p-0"
                            title={t('settings.admin.personalities.tooltips.set_default')}
                          >
                            <Star className="h-4 w-4" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            {...rowAct(`delete:${personality.id}`, () => handleDelete(personality))}
                            className="h-8 w-8 p-0 text-destructive hover:text-destructive"
                            title={t('settings.admin.personalities.tooltips.delete')}
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Create/Edit Dialog */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>
              {editingPersonality
                ? t('settings.admin.personalities.dialog.title_edit')
                : t('settings.admin.personalities.dialog.title_create')}
            </DialogTitle>
            <DialogDescription>
              {editingPersonality
                ? t('settings.admin.personalities.dialog.description_edit')
                : t('settings.admin.personalities.dialog.description_create')}
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-3">
                <Label htmlFor="code">{t('settings.admin.personalities.dialog.code_label')}</Label>
                <Input
                  id="code"
                  value={formData.code}
                  onChange={e => setFormData({ ...formData, code: e.target.value })}
                  placeholder={t('settings.admin.personalities.dialog.code_placeholder')}
                  required
                />
              </div>
              <div className="space-y-3">
                <Label htmlFor="emoji">
                  {t('settings.admin.personalities.dialog.emoji_label')}
                </Label>
                <Input
                  id="emoji"
                  value={formData.emoji}
                  onChange={e => setFormData({ ...formData, emoji: e.target.value })}
                  placeholder={t('settings.admin.personalities.dialog.emoji_placeholder')}
                  required
                  className="text-xl"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-3">
                <Label htmlFor="title">
                  {t('settings.admin.personalities.dialog.title_label')}
                </Label>
                <Input
                  id="title"
                  value={formData.title}
                  onChange={e => setFormData({ ...formData, title: e.target.value })}
                  placeholder={t('settings.admin.personalities.dialog.title_placeholder')}
                  required
                />
              </div>
              <div className="space-y-3">
                <Label htmlFor="sort_order">
                  {t('settings.admin.personalities.dialog.sort_order_label')}
                </Label>
                <Input
                  id="sort_order"
                  type="number"
                  value={formData.sort_order}
                  onChange={e =>
                    setFormData({ ...formData, sort_order: parseInt(e.target.value) || 0 })
                  }
                  min={0}
                />
              </div>
            </div>

            <div className="space-y-3">
              <Label htmlFor="description">
                {t('settings.admin.personalities.dialog.description_label')}
              </Label>
              <Textarea
                id="description"
                value={formData.description}
                onChange={e => setFormData({ ...formData, description: e.target.value })}
                placeholder={t('settings.admin.personalities.dialog.description_placeholder')}
                required
                rows={2}
              />
            </div>

            <div className="space-y-3">
              <Label htmlFor="prompt_instruction">
                {t('settings.admin.personalities.dialog.prompt_label')}
              </Label>
              <Textarea
                id="prompt_instruction"
                value={formData.prompt_instruction}
                onChange={e => setFormData({ ...formData, prompt_instruction: e.target.value })}
                placeholder={t('settings.admin.personalities.dialog.prompt_placeholder')}
                required
                rows={4}
              />
              <p className="text-xs text-muted-foreground">
                {t('settings.admin.personalities.dialog.prompt_hint')}
              </p>
            </div>

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setDialogOpen(false)}>
                {t('settings.admin.personalities.dialog.cancel')}
              </Button>
              <Button type="submit" isLoading={isPending}>
                {editingPersonality
                  ? t('settings.admin.personalities.dialog.save')
                  : t('settings.admin.personalities.dialog.create')}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );

  return (
    <SettingsSection
      value="admin-personalities"
      title={t('settings.admin.personalities.title')}
      description={t('settings.admin.personalities.description')}
      icon={Drama}
    >
      {content}
      {confirmDialog}
    </SettingsSection>
  );
}
