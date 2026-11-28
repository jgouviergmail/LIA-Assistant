/** Ingestion credentials and assistant access; readings live on the health page. */

'use client';

import { useCallback, useEffect, useState } from 'react';
import { Bot, HeartPulse, Key, Plus } from '@/lib/icons';
import { toast } from 'sonner';

import { IngestionApiPanel } from '@/components/ingestion/IngestionApiPanel';
import { useAuth } from '@/hooks/useAuth';
import { useHealthTokenSecret } from '@/hooks/useHealthTokenSecret';
import { useHealthMetrics } from '@/hooks/useHealthMetrics';
import { apiEndpointUrl } from '@/lib/api-client';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Switch } from '@/components/ui/switch';
import { ListSkeleton } from '@/components/ui/skeleton';
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

interface HealthMetricsSettingsProps {
  lng: Language;
}

const API_PREFIX = '/api/v1';
const INGEST_STEPS_PATH = '/api/v1/ingest/health/steps';
const INGEST_HEART_RATE_PATH = '/api/v1/ingest/health/heart_rate';

export function HealthMetricsSettings({ lng }: HealthMetricsSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const [openSections, setOpenSections] = useState<string[]>([]);
  const [newTokenLabel, setNewTokenLabel] = useState('');

  const { user, refreshUser } = useAuth();
  const {
    tokens,
    isLoading,
    error,
    isCreatingToken,
    isUpdatingAgentsPreference,
    createToken,
    revokeToken,
    updateAgentsEnabled,
  } = useHealthMetrics('day', 'settings');
  const { secret: justCreatedToken, issue, clear: clearSecret } = useHealthTokenSecret(createToken);

  const handleAgentsToggle = useCallback(
    async (enabled: boolean) => {
      const result = await updateAgentsEnabled(enabled);
      if (result) {
        await refreshUser();
        toast.success(
          enabled
            ? t('healthMetrics.agents.enabled_toast', 'Assistant santé activé.')
            : t('healthMetrics.agents.disabled_toast', 'Assistant santé désactivé.')
        );
      } else {
        toast.error(t('common.error', 'Une erreur est survenue.'));
      }
    },
    [updateAgentsEnabled, refreshUser, t]
  );

  const [ingestStepsUrl, setIngestStepsUrl] = useState<string>(INGEST_STEPS_PATH);
  const [ingestHeartRateUrl, setIngestHeartRateUrl] = useState<string>(INGEST_HEART_RATE_PATH);
  useEffect(() => {
    if (typeof window !== 'undefined') {
      // The API origin when one is configured: these URLs are pasted into an
      // external app, and the frontend origin only reaches the API where a
      // reverse proxy re-routes /api/v1/*. The fallback keeps today's
      // behaviour for a deployment that does exactly that.
      const absolute = (path: string) => {
        const built = apiEndpointUrl(path.replace(API_PREFIX, ''));
        return built.startsWith('http') ? built : `${window.location.origin}${path}`;
      };
      setIngestStepsUrl(absolute(INGEST_STEPS_PATH));
      setIngestHeartRateUrl(absolute(INGEST_HEART_RATE_PATH));
    }
  }, []);

  const handleCopy = useCallback(
    async (value: string, messageKey: string, defaultMessage: string) => {
      try {
        await navigator.clipboard.writeText(value);
        toast.success(t(messageKey, defaultMessage));
      } catch {
        toast.error(t('common.copyFailed'));
      }
    },
    [t]
  );

  const handleCreateToken = useCallback(async () => {
    const result = await issue(newTokenLabel.trim() || undefined);
    if (result === undefined) return;
    if (result) {
      setNewTokenLabel('');
      toast.success(t('healthMetrics.tokens.created', 'Jeton créé. Copiez-le maintenant.'));
    } else {
      toast.error(t('healthMetrics.tokens.createError', 'Impossible de créer le jeton.'));
    }
  }, [issue, newTokenLabel, t]);

  const handleRevokeToken = useCallback(
    async (tokenId: string) => {
      await revokeToken(tokenId);
      toast.success(t('healthMetrics.tokens.revoked', 'Jeton révoqué.'));
    },
    [revokeToken, t]
  );

  return (
    <SettingsSection
      value="health_metrics"
      title={t('healthMetrics.title', 'Données santé')}
      description={t('healthMetrics.settings_description')}
      icon={HeartPulse}
    >
      <div className="space-y-4">
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {t('common.error')}
          </p>
        )}
        {isLoading && <ListSkeleton rows={3} label={t('common.loading')} />}

        <Accordion
          type="multiple"
          value={openSections}
          onValueChange={setOpenSections}
          className="w-full space-y-2"
        >
          {/* =================================================================== */}
          {/* 1. Ingestion API */}
          {/* =================================================================== */}
          <AccordionItem value="ingestion" className="border rounded-lg bg-background px-3">
            <AccordionTrigger className="py-3 text-sm font-medium hover:no-underline">
              <span className="flex items-center gap-2">
                <Key className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                {t('healthMetrics.ingestion.title', "API d'ingestion")}
              </span>
            </AccordionTrigger>
            <AccordionContent>
              <div className="space-y-6 pb-2">
                <IngestionApiPanel
                  endpoints={[
                    {
                      id: 'health-ingest-steps-url',
                      label: t('healthMetrics.ingestion.stepsUrlLabel'),
                      url: ingestStepsUrl,
                    },
                    {
                      id: 'health-ingest-heart-rate-url',
                      label: t('healthMetrics.ingestion.heartRateUrlLabel'),
                      url: ingestHeartRateUrl,
                      hint: t('healthMetrics.ingestion.payloadHint'),
                    },
                  ]}
                  labels={{
                    copy: t('common.copy'),
                    close: t('common.close'),
                    show: t('common.show'),
                    hide: t('common.hide'),
                    secret: t('healthMetrics.tokens.justCreated'),
                  }}
                  secret={justCreatedToken}
                  onClearSecret={clearSecret}
                  onCopy={value => {
                    void handleCopy(value, 'healthMetrics.tokens.copied', 'Copié.');
                  }}
                />

                {/* Token creation */}
                <div className="space-y-3">
                  <Label
                    className="text-xs uppercase tracking-wide text-muted-foreground"
                    htmlFor="health-new-token-label"
                  >
                    {t('healthMetrics.tokens.newLabel', 'Nouveau jeton (libellé optionnel)')}
                  </Label>
                  <div className="flex gap-2">
                    <Input
                      id="health-new-token-label"
                      className="bg-card"
                      value={newTokenLabel}
                      onChange={e => setNewTokenLabel(e.target.value)}
                      placeholder={t('healthMetrics.tokens.labelPlaceholder', 'iPhone perso')}
                      maxLength={64}
                    />
                    <Button type="button" onClick={handleCreateToken} isLoading={isCreatingToken}>
                      <Plus className="h-4 w-4 mr-2" />
                      {t('healthMetrics.tokens.generate', 'Générer')}
                    </Button>
                  </div>
                </div>

                {/* Token list */}
                <div className="space-y-2">
                  <Label className="text-xs uppercase tracking-wide text-muted-foreground">
                    {t('healthMetrics.tokens.existing', 'Jetons existants')}
                  </Label>
                  {tokens.length === 0 ? (
                    <p className="text-sm text-muted-foreground italic">
                      {t('healthMetrics.tokens.none', 'Aucun jeton pour le moment.')}
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {tokens.map(token => (
                        <li
                          key={token.id}
                          className="flex items-center justify-between gap-3 rounded-lg border bg-card px-3 py-2"
                        >
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <code className="font-mono text-xs">{token.token_prefix}…</code>
                              {token.label && (
                                <span className="text-xs text-muted-foreground truncate">
                                  · {token.label}
                                </span>
                              )}
                              {token.revoked_at && (
                                <span className="text-xs font-medium text-destructive">
                                  ({t('healthMetrics.tokens.revokedBadge', 'révoqué')})
                                </span>
                              )}
                            </div>
                            <p className="text-px-11 text-muted-foreground mt-0.5">
                              {t('healthMetrics.tokens.createdOn', 'Créé le')}{' '}
                              {new Date(token.created_at).toLocaleString(lng)}
                              {token.last_used_at && (
                                <>
                                  {' · '}
                                  {t('healthMetrics.tokens.lastUsed', 'Dernière utilisation')}{' '}
                                  {new Date(token.last_used_at).toLocaleString(lng)}
                                </>
                              )}
                            </p>
                          </div>
                          {!token.revoked_at && (
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              onClick={() => handleRevokeToken(token.id)}
                            >
                              {t('healthMetrics.tokens.revoke', 'Révoquer')}
                            </Button>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </AccordionContent>
          </AccordionItem>

          {/* =================================================================== */}
          {/* 2. Assistant toggle (v1.17.2) */}
          {/* =================================================================== */}
          <AccordionItem value="assistant" className="border rounded-lg bg-background px-3">
            <AccordionTrigger className="py-3 text-sm font-medium hover:no-underline">
              <span className="flex items-center gap-2">
                <Bot className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                {t('healthMetrics.agents.title', 'Assistant')}
              </span>
            </AccordionTrigger>
            <AccordionContent>
              <div className="space-y-3 pb-2">
                <p className="text-sm text-muted-foreground">
                  {t(
                    'healthMetrics.agents.description',
                    'Autorisez l’assistant à lire vos données de santé pour répondre à vos questions, les intégrer aux notifications proactives, et enrichir ses journaux et mémoires.'
                  )}
                </p>
                <div className="flex items-center justify-between gap-3 rounded-lg border bg-card p-3">
                  <div className="space-y-0.5">
                    <Label htmlFor="health-metrics-agents-toggle" className="text-sm font-medium">
                      {t('healthMetrics.agents.toggle', 'Accès de l’assistant')}
                    </Label>
                    <p className="text-xs text-muted-foreground">
                      {user?.health_metrics_agents_enabled
                        ? t(
                            'healthMetrics.agents.enabled_hint',
                            'L’assistant peut consulter vos données de santé (pas, rythme cardiaque).'
                          )
                        : t(
                            'healthMetrics.agents.disabled_hint',
                            'L’assistant n’a pas accès à vos données de santé (désactivé par défaut).'
                          )}
                    </p>
                  </div>
                  <Switch
                    id="health-metrics-agents-toggle"
                    checked={!!user?.health_metrics_agents_enabled}
                    busy={isUpdatingAgentsPreference}
                    onCheckedChange={handleAgentsToggle}
                  />
                </div>
              </div>
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </div>
    </SettingsSection>
  );
}
