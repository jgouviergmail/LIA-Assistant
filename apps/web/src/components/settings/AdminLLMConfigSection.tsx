'use client';

import { useEffect, useId, useState } from 'react';
import { toast } from 'sonner';
import {
  AlertTriangle,
  Cpu,
  HelpCircle,
  Key,
  Loader2,
  RotateCcw,
  Save,
  Settings2,
  Trash2,
  Eye,
  EyeOff,
} from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { ListSkeleton } from '@/components/ui/skeleton';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { HeadingRule } from '@/components/ui/heading-rule';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { useLLMConfig } from '@/hooks/useLLMConfig';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useVoiceLanguageFilter } from '@/hooks/useVoiceLanguageFilter';
import { usePressedButton } from '@/hooks/usePressedButton';
import { VoiceLanguageFilter } from '@/components/voice/VoiceLanguageFilter';
import { fromK, toK } from '@/lib/llm-config/context-window';
import { useTranslation } from '@/i18n/client';
import type { BaseSettingsProps } from '@/types/settings';
import type {
  LLMTypeConfig,
  LLMTypeConfigUpdate,
  ModelCapabilities,
  OllamaModelCapabilities,
  OllamaModelsResponse,
  PowerTier,
  ProviderKeyStatus,
  ReasoningEffortValue,
  VoicesResponse,
} from '@/types/llm-config';
import { orderedCategories } from '@/types/llm-config';
import { LLM_CATEGORY_ICONS } from './llm-config/categoryIcons';
import { FishAudioTuning, FishPinnedVoices } from './llm-config/FishAudioTuning';
import { ReasoningWidget } from './llm-config/ReasoningWidget';
import {
  formatReasoningValue,
  modelReasons,
  reasoningIsActive,
} from './llm-config/reasoningHelpers';
import {
  DEFAULT_ELEVENLABS_VOICE_SETTINGS,
  ELEVENLABS_OUTPUT_FORMATS,
  OPENAI_RESPONSE_FORMATS,
  budgetThatApplies,
  buildConfigUpdate,
  computeAvailableModels,
  configSaveError,
  exceededOutputCap,
  findModelCapabilities,
  formAfterModelChange,
  formAfterProviderChange,
  formAsShown,
  formForSave,
  formFromConfig,
  isAnthropicThinkingActive,
  isFieldModified,
  offeredProviders,
  parseProviderConfig,
  reasoningThatRuns,
  resolveTtsProvider,
  samplingVisibility,
  ttsConfigAfterModelChange,
  voiceCatalogueRequest,
  type SamplingVisibility,
  type SetTtsKey,
  type TTSProviderConfig,
  type TtsProvider,
} from './llm-config/configDialogHelpers';
import type { TextTranslator } from '@/i18n/types';

// --- Provider Key Row ---

function ProviderKeyRow({
  provider,
  onUpdate,
  onDelete,
  updating,
  t,
}: {
  provider: ProviderKeyStatus;
  onUpdate: (provider: string, key: string) => Promise<void>;
  onDelete: (provider: string) => Promise<void>;
  updating: boolean;
  t: (key: string) => string;
}) {
  const [editing, setEditing] = useState(false);
  // One flag for every provider row: only the button pressed here says it is on its way.
  const act = usePressedButton<'save' | 'delete'>(updating);
  const [keyValue, setKeyValue] = useState('');
  const [showKey, setShowKey] = useState(false);
  const isOllama = provider.provider === 'ollama';
  // One row per provider, so the name must be per-instance. The heading already
  // reads "<Provider> (API key)" in the active locale — the field borrows it
  // rather than adding a seventh translation of the same words.
  const headingId = useId();

  const handleSave = async () => {
    if (!keyValue.trim()) return;
    try {
      await onUpdate(provider.provider, keyValue.trim());
      setEditing(false);
      setKeyValue('');
      toast.success(t('settings.admin.llmConfig.providers.updated'));
    } catch {
      toast.error(t('settings.admin.llmConfig.providers.error'));
    }
  };

  const handleDelete = async () => {
    try {
      await onDelete(provider.provider);
      toast.success(t('settings.admin.llmConfig.providers.deleted'));
    } catch {
      toast.error(t('settings.admin.llmConfig.providers.error'));
    }
  };

  return (
    <div className="flex items-center justify-between rounded-lg border bg-background p-3">
      <div className="flex items-center gap-3">
        <Key className="h-4 w-4 text-muted-foreground" />
        <div>
          <div id={headingId} className="font-medium text-sm">
            {provider.display_name}
            <span className="ml-1.5 text-xs font-normal text-muted-foreground">
              (
              {isOllama
                ? t('settings.admin.llmConfig.providers.baseUrl')
                : t('settings.admin.llmConfig.providers.apiKey')}
              )
            </span>
          </div>
          <div className="flex items-center gap-1.5 mt-0.5">
            {provider.masked_key && (
              <span className="text-xs text-muted-foreground font-mono">{provider.masked_key}</span>
            )}
            {!provider.has_db_key && (
              <span className="text-xs text-destructive">
                {t('settings.admin.llmConfig.providers.notConfigured')}
              </span>
            )}
          </div>
        </div>
      </div>
      <div className="flex items-center gap-2">
        {editing ? (
          <>
            {/* The width belongs to the `relative` box, not the field: that
                box is what positions the absolute reveal button, and the
                field's own `FieldFrame` wrapper is `w-full` regardless. */}
            <div className="relative w-48">
              <Input
                aria-labelledby={headingId}
                data-selection-assist="off"
                type={isOllama || showKey ? 'text' : 'password'}
                value={keyValue}
                onChange={e => setKeyValue(e.target.value)}
                placeholder={isOllama ? 'http://localhost:11434' : 'sk-...'}
                className="w-full pr-8 text-xs"
              />
              <button
                type="button"
                onClick={() => setShowKey(!showKey)}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              >
                {showKey ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              </button>
            </div>
            <Button size="sm" {...act('save', handleSave, !keyValue.trim())}>
              <Save className="h-3.5 w-3.5" />
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setEditing(false);
                setKeyValue('');
              }}
            >
              {t('common.cancel')}
            </Button>
          </>
        ) : (
          <>
            <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
              {t('settings.admin.llmConfig.providers.edit')}
            </Button>
            {provider.has_db_key && (
              <Button
                size="sm"
                variant="outline"
                className="text-destructive hover:text-destructive"
                {...act('delete', handleDelete)}
                aria-label={t('settings.admin.llmConfig.providers.deleteKey')}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            )}
          </>
        )}
      </div>
    </div>
  );
}

// --- LLM Type Config Card ---

/**
 * Background style per power tier — a pale tint for at-a-glance identification, in the
 * theme's tokens (owner rules 2026-11-24 and 2026-12-05): the tier is the weight of the
 * model a slot NEEDS, declared per slot by the API (high red, medium blue, low green),
 * whatever model it is pointed at; a slot with none keeps the neutral card.
 */
const POWER_TIER_STYLES: Record<PowerTier, string> = {
  high: 'bg-destructive/5 border-destructive/30',
  medium: 'bg-primary/5 border-primary/20',
  low: 'bg-success/5 border-success/30',
};

function LLMTypeCard({
  config,
  onEdit,
  modelCapabilities,
  t,
}: {
  config: LLMTypeConfig;
  onEdit: (config: LLMTypeConfig) => void;
  /** DB-sourced capabilities for the currently configured model. Sourced
   * from GET /llm-config/metadata; missing when the configured model is
   * not (or no longer) registered. */
  modelCapabilities?: ModelCapabilities;
  t: TextTranslator;
}) {
  // The resolved ladder + supports_temperature directly (Philosophy A: raw
  // truth). is_reasoning_model alone is ambiguous — a model can reason with no
  // level control at all (an always-on family), and would then show an E:
  // badge for a setting the admin cannot reach. The level is the one the
  // slot RUNS at: a slot moved to another model keeps its own default level,
  // which that model serves through its ladder (owner rule, 2026-12-22).
  const reasoning = reasoningThatRuns(config, modelCapabilities);
  const hasEffort = modelReasons(modelCapabilities) && reasoningIsActive(reasoning);
  const showsTemp = modelCapabilities?.supports_temperature ?? true;
  // A budget chosen for the previous model survives a model switch: the
  // request is held to the cap, and the card says the stored figure is stale.
  const outputCap = exceededOutputCap(config.effective.max_tokens, modelCapabilities);
  const tierClass = config.info.power_tier ? POWER_TIER_STYLES[config.info.power_tier] : '';
  return (
    // Real button semantics (audit F012/F013): the whole card opens the edit
    // modal, so it must be reachable and operable with the keyboard. It has
    // no interactive descendants, making role="button" valid here.
    <div
      role="button"
      tabIndex={0}
      className={`rounded-lg border p-3 cursor-pointer hover:brightness-95 dark:hover:brightness-110 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${tierClass}`}
      onClick={() => onEdit(config)}
      onKeyDown={e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onEdit(config);
        }
      }}
    >
      <div className="flex items-center justify-between mb-0.5">
        <span className="font-medium text-sm">{config.info.display_name}</span>
        {config.is_overridden ? (
          <Badge variant="default" className="text-px-10 px-1.5 py-0">
            {t('settings.admin.llmConfig.types.overridden')}
          </Badge>
        ) : (
          <Badge variant="secondary" className="text-px-10 px-1.5 py-0">
            {t('settings.admin.llmConfig.types.default')}
          </Badge>
        )}
      </div>
      <p className="text-px-11 text-muted-foreground mb-1.5 line-clamp-1">
        {t(config.info.description_key)}
      </p>
      <div className="text-xs text-muted-foreground flex items-center gap-2">
        <span>{config.effective.provider}</span>
        <span className="text-muted-foreground">/</span>
        <span className="font-mono">{config.effective.model}</span>
        <span className="text-muted-foreground">|</span>
        {hasEffort && <span>E:{formatReasoningValue(reasoning)}</span>}
        {hasEffort && showsTemp && <span className="text-muted-foreground">+</span>}
        {showsTemp && <span>T:{config.effective.temperature}</span>}
      </div>
      {outputCap !== null && (
        <Badge
          variant="warning"
          size="sm"
          className="mt-1.5"
          icon={<AlertTriangle className="h-3 w-3" aria-hidden="true" />}
        >
          {t('settings.admin.llmConfig.types.maxTokensAboveCap', { cap: outputCap })}
        </Badge>
      )}
    </div>
  );
}

// --- Parameter Tooltip ---

function ParamTooltip({ text }: { text: string }) {
  return (
    <span className="group relative inline-flex ml-1">
      <HelpCircle className="h-3.5 w-3.5 text-muted-foreground cursor-help" />
      <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-1.5 w-56 rounded-xl bg-popover px-3 py-2 text-px-11 text-popover-foreground shadow-md border opacity-0 pointer-events-none group-hover:opacity-100 group-hover:pointer-events-auto transition-opacity z-50 leading-relaxed">
        {text}
      </span>
    </span>
  );
}

// --- Shared dialog field primitives (audit F011) ---

/** Field header: label + optional tooltip + "overridden" badge when modified. */
function OverridableFieldLabel({
  labelKey,
  tooltipKey,
  modified,
  t,
  labelId,
}: {
  labelKey: string;
  tooltipKey?: string;
  modified: boolean;
  t: (key: string) => string;
  /** id set on the visible label so the control can reference it (F012). */
  labelId?: string;
}) {
  return (
    <div className="flex items-center gap-2">
      <Label id={labelId}>{t(labelKey)}</Label>
      {tooltipKey && <ParamTooltip text={t(tooltipKey)} />}
      {modified && (
        <Badge variant="default" className="text-px-10 px-1 py-0">
          {t('settings.admin.llmConfig.types.overridden')}
        </Badge>
      )}
    </div>
  );
}

/** Labelled range slider with a monospace value display (the four sampling
 * params share this exact layout). */
function RangeParam({
  labelKey,
  tooltipKey,
  modified,
  min,
  max,
  step,
  fallback,
  decimals,
  value,
  onChange,
  t,
}: {
  labelKey: string;
  tooltipKey: string;
  modified: boolean;
  min: number;
  max: number;
  step: number;
  fallback: number;
  decimals: number;
  value: number | null | undefined;
  onChange: (value: number) => void;
  t: (key: string) => string;
}) {
  // Accessible name = the visible label (F012): useId guarantees a unique,
  // stable per-instance id, aria-labelledby makes the association explicit.
  const labelId = useId();
  return (
    <div className="space-y-1.5">
      <OverridableFieldLabel
        labelKey={labelKey}
        tooltipKey={tooltipKey}
        modified={modified}
        t={t}
        labelId={labelId}
      />
      <div className="flex items-center gap-3">
        <input
          type="range"
          aria-labelledby={labelId}
          min={min}
          max={max}
          step={step}
          value={value ?? fallback}
          onChange={e => onChange(parseFloat(e.target.value))}
          className="flex-1"
        />
        <span className="text-sm font-mono w-10 text-right">{value?.toFixed(decimals)}</span>
      </div>
    </div>
  );
}

/** Labelled number input (max_tokens / timeout) — parse semantics stay with
 * the caller via onValueChange(raw). A `warning` is drawn under the input and
 * describes it, so a screen reader hears it with the field. */
function NumberField({
  labelKey,
  tooltipKey,
  modified,
  value,
  placeholder,
  max,
  warning,
  onValueChange,
  t,
}: {
  labelKey: string;
  tooltipKey: string;
  modified: boolean;
  value: number | null | undefined;
  placeholder?: string;
  max?: number;
  warning?: string;
  onValueChange: (raw: string) => void;
  t: (key: string) => string;
}) {
  // Accessible name = the visible label (F012), unique per instance.
  const labelId = useId();
  const warningId = useId();
  return (
    <div className="space-y-1.5">
      <OverridableFieldLabel
        labelKey={labelKey}
        tooltipKey={tooltipKey}
        modified={modified}
        t={t}
        labelId={labelId}
      />
      <Input
        aria-labelledby={labelId}
        aria-describedby={warning ? warningId : undefined}
        type="number"
        min="1"
        max={max}
        value={value ?? ''}
        onChange={e => onValueChange(e.target.value)}
        placeholder={placeholder}
      />
      {warning && (
        <p id={warningId} className="flex items-start gap-1.5 text-xs text-warning">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-px" aria-hidden="true" />
          <span>{warning}</span>
        </p>
      )}
    </div>
  );
}

// --- TTS Provider-specific configuration block ---

/** Voice picker: catalogue select when the live/static list is available,
 * free-text voice-id input otherwise. */
function TtsVoicePicker({
  labelKey,
  value,
  options,
  loading,
  onChange,
  t,
}: {
  labelKey: string;
  value: string;
  options: VoicesResponse['voices'];
  loading: boolean;
  onChange: (voiceId: string) => void;
  t: (key: string) => string;
}) {
  // Accessible name = the visible label (F012): the label names whichever
  // control the branch below renders — the catalogue select or the free input.
  const labelId = useId();
  return (
    <div className="space-y-3">
      <Label id={labelId}>{t(labelKey)}</Label>
      {loading ? (
        <div className="flex items-center gap-2 text-sm text-muted-foreground py-1.5">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          {t('settings.admin.llmConfig.voiceTts.loadingVoices')}
        </div>
      ) : options.length > 0 ? (
        <Select value={value} onValueChange={onChange}>
          <SelectTrigger aria-labelledby={labelId}>
            <SelectValue placeholder={t('settings.admin.llmConfig.voiceTts.pickVoice')} />
          </SelectTrigger>
          <SelectContent>
            {options.map(o => (
              <SelectItem key={o.voice_id} value={o.voice_id}>
                {o.label}
                {o.language ? ` · ${o.language}` : ''}
                {o.source
                  ? ` · ${t(`settings.admin.llmConfig.voiceTts.voiceSource.${o.source}`)}`
                  : ''}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        <Input
          aria-labelledby={labelId}
          value={value}
          onChange={e => onChange(e.target.value)}
          placeholder={t('settings.admin.llmConfig.voiceTts.voiceIdPlaceholder')}
        />
      )}
    </div>
  );
}

/** Edge — SSML rate / pitch / volume strings (e.g. "+10%", "-2Hz"). */
function EdgeTuning({
  providerConfig,
  setKey,
  t,
}: {
  providerConfig: TTSProviderConfig;
  setKey: SetTtsKey;
  t: (key: string) => string;
}) {
  return (
    <div className="grid grid-cols-3 gap-2">
      <EdgeTuningField
        labelKey="settings.admin.llmConfig.voiceTts.rate"
        value={providerConfig.rate}
        onChange={raw => setKey('rate', raw)}
        placeholder="+10%"
        t={t}
      />
      <EdgeTuningField
        labelKey="settings.admin.llmConfig.voiceTts.pitch"
        value={providerConfig.pitch}
        onChange={raw => setKey('pitch', raw)}
        placeholder="+0Hz"
        t={t}
      />
      <EdgeTuningField
        labelKey="settings.admin.llmConfig.voiceTts.volume"
        value={providerConfig.volume}
        onChange={raw => setKey('volume', raw)}
        placeholder="+0%"
        t={t}
      />
    </div>
  );
}

/** One Edge TTS prosody field — the three share this exact layout. */
function EdgeTuningField({
  labelKey,
  value,
  onChange,
  placeholder,
  t,
}: {
  labelKey: string;
  value: string | undefined;
  onChange: (raw: string) => void;
  placeholder: string;
  t: (key: string) => string;
}) {
  // Three instances side by side, so the id must be per-instance.
  const fieldId = useId();
  return (
    <div className="space-y-3">
      <Label className="text-xs" htmlFor={fieldId}>
        {t(labelKey)}
      </Label>
      <Input
        id={fieldId}
        value={value ?? ''}
        onChange={e => onChange(e.target.value)}
        placeholder={placeholder}
      />
    </div>
  );
}

/** OpenAI — speed (0.25..4.0) + response audio container format. */
function OpenAITuning({
  providerConfig,
  setKey,
  t,
}: {
  providerConfig: TTSProviderConfig;
  setKey: SetTtsKey;
  t: (key: string) => string;
}) {
  // Accessible name for the speed slider = its visible label (F012); the
  // format list is named the same way (a combobox takes no name from its content).
  const speedLabelId = useId();
  const formatLabelId = useId();
  return (
    <>
      <div className="space-y-3">
        <Label id={speedLabelId}>{t('settings.admin.llmConfig.voiceTts.speed')}</Label>
        <div className="flex items-center gap-3">
          <input
            type="range"
            aria-labelledby={speedLabelId}
            min="0.25"
            max="4"
            step="0.05"
            value={providerConfig.speed ?? 1.0}
            onChange={e => setKey('speed', parseFloat(e.target.value))}
            className="flex-1"
          />
          <span className="text-sm font-mono w-12 text-right">
            {(providerConfig.speed ?? 1.0).toFixed(2)}x
          </span>
        </div>
      </div>
      <div className="space-y-3">
        <Label id={formatLabelId}>{t('settings.admin.llmConfig.voiceTts.responseFormat')}</Label>
        <Select
          value={providerConfig.response_format ?? 'mp3'}
          onValueChange={v => setKey('response_format', v)}
        >
          <SelectTrigger aria-labelledby={formatLabelId}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {OPENAI_RESPONSE_FORMATS.map(f => (
              <SelectItem key={f} value={f}>
                {f}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
    </>
  );
}

/** One ElevenLabs voice_settings slider (stability / similarity / style share
 * the exact 0..1 step-0.05 layout with a 2-decimal display). */
function VoiceSettingSlider({
  labelKey,
  value,
  onChange,
  t,
}: {
  labelKey: string;
  value: number;
  onChange: (value: number) => void;
  t: (key: string) => string;
}) {
  // Accessible name = the visible label (F012), unique per instance.
  const labelId = useId();
  return (
    <div className="space-y-3">
      <Label id={labelId}>{t(labelKey)}</Label>
      <div className="flex items-center gap-3">
        <input
          type="range"
          aria-labelledby={labelId}
          min="0"
          max="1"
          step="0.05"
          value={value}
          onChange={e => onChange(parseFloat(e.target.value))}
          className="flex-1"
        />
        <span className="text-sm font-mono w-12 text-right">{value.toFixed(2)}</span>
      </div>
    </div>
  );
}

/** ElevenLabs — output container + voice_settings (stability/similarity/style). */
function ElevenLabsTuning({
  providerConfig,
  setKey,
  setVoiceSetting,
  t,
}: {
  providerConfig: TTSProviderConfig;
  setKey: SetTtsKey;
  setVoiceSetting: <K extends keyof NonNullable<TTSProviderConfig['voice_settings']>>(
    key: K,
    value: NonNullable<TTSProviderConfig['voice_settings']>[K]
  ) => void;
  t: (key: string) => string;
}) {
  const settings = providerConfig.voice_settings;
  // Speaker-boost checkbox: explicit label association (F012); htmlFor
  // gives native label-click toggling as a bonus.
  const boostLabelId = useId();
  const boostInputId = useId();
  const formatLabelId = useId();
  return (
    <>
      <div className="space-y-3">
        <Label id={formatLabelId}>{t('settings.admin.llmConfig.voiceTts.outputFormat')}</Label>
        <Select
          value={providerConfig.output_format ?? 'mp3_44100_128'}
          onValueChange={v => setKey('output_format', v)}
        >
          <SelectTrigger aria-labelledby={formatLabelId}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {ELEVENLABS_OUTPUT_FORMATS.map(f => (
              <SelectItem key={f} value={f}>
                {f}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <VoiceSettingSlider
        labelKey="settings.admin.llmConfig.voiceTts.stability"
        value={settings?.stability ?? DEFAULT_ELEVENLABS_VOICE_SETTINGS.stability}
        onChange={v => setVoiceSetting('stability', v)}
        t={t}
      />
      <VoiceSettingSlider
        labelKey="settings.admin.llmConfig.voiceTts.similarityBoost"
        value={settings?.similarity_boost ?? DEFAULT_ELEVENLABS_VOICE_SETTINGS.similarity_boost}
        onChange={v => setVoiceSetting('similarity_boost', v)}
        t={t}
      />
      <VoiceSettingSlider
        labelKey="settings.admin.llmConfig.voiceTts.style"
        value={settings?.style ?? DEFAULT_ELEVENLABS_VOICE_SETTINGS.style}
        onChange={v => setVoiceSetting('style', v)}
        t={t}
      />
      <div className="flex items-center justify-between">
        <Label id={boostLabelId} htmlFor={boostInputId} className="text-sm">
          {t('settings.admin.llmConfig.voiceTts.useSpeakerBoost')}
        </Label>
        <input
          id={boostInputId}
          type="checkbox"
          aria-labelledby={boostLabelId}
          checked={
            settings?.use_speaker_boost ?? DEFAULT_ELEVENLABS_VOICE_SETTINGS.use_speaker_boost
          }
          onChange={e => setVoiceSetting('use_speaker_boost', e.target.checked)}
          className="h-4 w-4"
        />
      </div>
    </>
  );
}

/** The male and female pickers of a voice slot, over the catalogue narrowed to the
 * administrator's language — voices that name none speak every one — and then by
 * gender: gender-less voices join both lists (e.g. OpenAI's "alloy"/"fable"). The
 * voices the slot holds always stay in their own list. */
function TtsVoicePickers({
  lng,
  providerConfig,
  setKey,
  voices,
  loading,
  t,
}: {
  lng: BaseSettingsProps['lng'];
  providerConfig: TTSProviderConfig;
  setKey: SetTtsKey;
  voices: VoicesResponse['voices'];
  loading: boolean;
  t: (key: string) => string;
}) {
  const language = useVoiceLanguageFilter(voices, lng, [
    providerConfig.voice_male,
    providerConfig.voice_female,
  ]);
  const forGender = (gender: 'male' | 'female') =>
    language.shown.filter(voice => voice.gender === gender || voice.gender === null);
  return (
    <>
      {language.narrows && (
        <VoiceLanguageFilter lng={lng} only={language.only} onOnlyChange={language.setOnly} />
      )}
      <TtsVoicePicker
        labelKey="settings.admin.llmConfig.voiceTts.voiceMale"
        value={providerConfig.voice_male ?? ''}
        options={forGender('male')}
        loading={loading}
        onChange={v => setKey('voice_male', v)}
        t={t}
      />
      <TtsVoicePicker
        labelKey="settings.admin.llmConfig.voiceTts.voiceFemale"
        value={providerConfig.voice_female ?? ''}
        options={forGender('female')}
        loading={loading}
        onChange={v => setKey('voice_female', v)}
        t={t}
      />
    </>
  );
}

/** Renders the voice pickers (male / female) plus provider-specific tuning
 * inputs for the voice_tts LLM type. Bound to a parsed ``provider_config``
 * object exposed by the parent dialog; serialisation back to JSONB happens
 * only at save time so the form can stay schema-aware. */
function TTSProviderConfigBlock({
  lng,
  provider,
  providerConfig,
  setProviderConfig,
  voicesData,
  voicesLoading,
  onPinsChanged,
  t,
}: {
  lng: BaseSettingsProps['lng'];
  provider: TtsProvider;
  providerConfig: TTSProviderConfig;
  setProviderConfig: React.Dispatch<React.SetStateAction<TTSProviderConfig>>;
  voicesData: VoicesResponse | null;
  voicesLoading: boolean;
  /** A pin changed the Fish Audio catalogue: the pickers read it again. */
  onPinsChanged: () => void;
  t: (key: string) => string;
}) {
  const setKey: SetTtsKey = (key, value) => setProviderConfig(prev => ({ ...prev, [key]: value }));

  const setVoiceSetting = <K extends keyof NonNullable<TTSProviderConfig['voice_settings']>>(
    key: K,
    value: NonNullable<TTSProviderConfig['voice_settings']>[K]
  ) =>
    setProviderConfig(prev => ({
      ...prev,
      voice_settings: {
        ...DEFAULT_ELEVENLABS_VOICE_SETTINGS,
        ...prev.voice_settings,
        [key]: value,
      },
    }));

  const voices = voicesData?.voices ?? [];

  return (
    <div className="space-y-4 rounded-lg border p-3 bg-background [--lia-field-background:var(--color-card)]">
      <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
        {t('settings.admin.llmConfig.voiceTts.sectionTitle')}
      </div>

      <TtsVoicePickers
        lng={lng}
        providerConfig={providerConfig}
        setKey={setKey}
        voices={voices}
        loading={voicesLoading}
        t={t}
      />

      {provider === 'edge' && <EdgeTuning providerConfig={providerConfig} setKey={setKey} t={t} />}
      {provider === 'openai' && (
        <OpenAITuning providerConfig={providerConfig} setKey={setKey} t={t} />
      )}
      {provider === 'elevenlabs' && (
        <ElevenLabsTuning
          providerConfig={providerConfig}
          setKey={setKey}
          setVoiceSetting={setVoiceSetting}
          t={t}
        />
      )}
      {provider === 'fishaudio' && (
        <>
          <FishAudioTuning providerConfig={providerConfig} setKey={setKey} t={t} />
          <FishPinnedVoices lng={lng} voices={voices} onPinsChanged={onPinsChanged} t={t} />
        </>
      )}

      {voicesData?.source === 'live' && provider === 'elevenlabs' && (
        <p className="text-px-11 text-success">
          {t('settings.admin.llmConfig.voiceTts.liveCatalogue')}
        </p>
      )}
      {voicesData?.source === 'live' && provider === 'fishaudio' && (
        <p className="text-px-11 text-success">
          {t('settings.admin.llmConfig.voiceTts.liveCatalogueFish')}
        </p>
      )}
      {provider === 'ollama' && (
        <p className="text-px-11 text-muted-foreground">
          {t('settings.admin.llmConfig.voiceTts.ollamaVoices')}
        </p>
      )}
    </div>
  );
}

// --- Edit Dialog ---

/** Provider selector: only the providers that can fill a slot of the LLM type's
 * required_kind are proposed (`offeredProviders`). Switching wipes model +
 * reasoning_effort (+ the TTS tuning, which is provider-scoped). */
function ProviderField({
  form,
  offered,
  modified,
  onProviderChange,
  t,
}: {
  form: LLMTypeConfigUpdate;
  /** The providers the slot may choose, in the catalogue's order. */
  offered: string[];
  modified: boolean;
  onProviderChange: (provider: string) => void;
  t: (key: string) => string;
}) {
  // Accessible name = the visible label (F012): a combobox takes none from its content.
  const labelId = useId();
  return (
    <div className="space-y-1.5">
      <OverridableFieldLabel
        labelKey="settings.admin.llmConfig.fields.provider"
        modified={modified}
        t={t}
        labelId={labelId}
      />
      <Select value={form.provider ?? ''} onValueChange={onProviderChange}>
        <SelectTrigger aria-labelledby={labelId}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {offered.map(p => (
            <SelectItem key={p} value={p}>
              {p}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

/** Model selector: live Ollama spinner → catalogue select → "no compatible
 * model" notice → free-text input, plus the Ollama live/fallback source note. */
function ModelField({
  form,
  availableModels,
  requiredCaps,
  ollamaLoading,
  ollamaData,
  modified,
  onModelChange,
  onFreeTextModel,
  t,
}: {
  form: LLMTypeConfigUpdate;
  availableModels: string[];
  requiredCaps: string[];
  ollamaLoading: boolean;
  ollamaData: OllamaModelsResponse | null;
  modified: boolean;
  onModelChange: (modelId: string) => void;
  onFreeTextModel: (raw: string) => void;
  /** Interpolating: the undescribed-tags notice carries a count. */
  t: TextTranslator;
}) {
  // Accessible name = the visible label (F012). The label names whichever
  // control this branch renders — the catalogue select or the free-text input.
  const labelId = useId();
  return (
    <div className="space-y-1.5">
      <OverridableFieldLabel
        labelKey="settings.admin.llmConfig.fields.model"
        modified={modified}
        t={t}
        labelId={labelId}
      />
      {form.provider === 'ollama' && ollamaLoading ? (
        <div className="flex items-center gap-2 text-sm text-muted-foreground py-1.5">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          {t('settings.admin.llmConfig.ollama.loading')}
        </div>
      ) : availableModels.length > 0 ? (
        <Select value={form.model ?? ''} onValueChange={onModelChange}>
          <SelectTrigger aria-labelledby={labelId}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {availableModels.map(m => (
              <SelectItem key={m} value={m}>
                {m}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : requiredCaps.length > 0 && form.provider ? (
        <p className="text-sm text-muted-foreground italic">
          {t('settings.admin.llmConfig.no_compatible_model')}
        </p>
      ) : (
        <Input
          aria-labelledby={labelId}
          value={form.model ?? ''}
          onChange={e => onFreeTextModel(e.target.value)}
          placeholder="model-name"
        />
      )}
      <OllamaCatalogueNote
        provider={form.provider}
        loading={ollamaLoading}
        data={ollamaData}
        t={t}
      />
    </div>
  );
}

/**
 * What the Ollama server said about its OWN catalogue, under the picker.
 *
 * Two sentences that belong together — where the list came from, and what it
 * could not describe — extracted from `ModelField` so the picker's four render
 * branches stay readable. Both are drawn under ONE condition: a note saying
 * « live » while a refresh is in flight, next to a silent second line, told two
 * different stories about the same listing.
 *
 * @param props.provider - The configured provider; anything but Ollama draws
 *   nothing at all.
 * @param props.loading - True while the listing is being fetched.
 * @param props.data - What the server answered, or null.
 * @param props.t - The caller's translator; the second sentence interpolates a
 *   count.
 * @returns The notes, or null.
 */
function OllamaCatalogueNote({
  provider,
  loading,
  data,
  t,
}: {
  provider: string | null | undefined;
  loading: boolean;
  data: OllamaModelsResponse | null;
  t: TextTranslator;
}) {
  if (provider !== 'ollama' || loading || !data) return null;
  const live = data.source === 'live';
  const undescribed = data.undescribed?.length ?? 0;
  return (
    <>
      <p className={`text-px-11 mt-1 ${live ? 'text-success' : 'text-warning'}`}>
        {t(`settings.admin.llmConfig.ollama.${live ? 'live' : 'fallback'}`)}
      </p>
      {/* Tags the server listed and described NOTHING about carry no
          capabilities rather than a guess (ADR-278), so the picker cannot
          offer them — but the field above still accepts a typed name, and a
          silent absence would read as "the server does not have it". */}
      {undescribed > 0 && (
        <p className="text-px-11 mt-1 text-warning">
          {t('settings.admin.llmConfig.ollama.undescribed', { count: undescribed })}
        </p>
      )}
    </>
  );
}

/** The reasoning control (+ the Anthropic sampling-constraint note).
 *
 * The separate global 'effort' selector that used to live here is gone with
 * the column behind it (ADR-245): it produced the same Anthropic kwarg as
 * reasoning_effort, and whichever arrived last in the constructor kwargs won. */
function ReasoningSection({
  form,
  caps,
  anthropicThinkingActive,
  isModified,
  onReasoningChange,
  t,
}: {
  form: LLMTypeConfigUpdate;
  caps: ModelCapabilities | undefined;
  anthropicThinkingActive: boolean;
  isModified: (field: keyof LLMTypeConfigUpdate) => boolean;
  onReasoningChange: (next: ReasoningEffortValue) => void;
  // The reasoning widget interpolates (the budget range), so this branch of
  // the tree declares the translator it actually receives rather than the
  // one-argument narrowing the older sections use.
  t: TextTranslator;
}) {
  return (
    <>
      {/* Driven by the model's RESOLVED ladder: the widget renders nothing
          when the model offers no level, so no outer guard is needed. */}
      {form.provider && form.model && caps && (
        <div className="space-y-1.5">
          <OverridableFieldLabel
            labelKey="settings.admin.llmConfig.fields.reasoningEffort"
            tooltipKey="settings.admin.llmConfig.tooltips.reasoningEffort"
            modified={isModified('reasoning_effort')}
            t={t}
          />
          <ReasoningWidget
            caps={caps}
            value={form.reasoning_effort ?? null}
            onChange={onReasoningChange}
            t={t}
          />
          {anthropicThinkingActive && (
            <p className="text-xs text-muted-foreground">
              {t('settings.admin.llmConfig.constraints.reasoningTemp')}
            </p>
          )}
        </div>
      )}
    </>
  );
}

/** Dialog-side dynamic catalogues: live Ollama models (fetched only while the
 * Ollama provider is selected) and the TTS voice catalogue (fetched only for
 * TTS types on a supported provider — any other provider keeps voicesData
 * null). */
function useLlmDialogQueries(
  config: LLMTypeConfig | null,
  form: LLMTypeConfigUpdate,
  open: boolean
) {
  // Dynamic Ollama model discovery: fetch only when Ollama is selected
  const { data: ollamaData, loading: ollamaLoading } = useApiQuery<OllamaModelsResponse>(
    '/admin/llm-config/providers/ollama/models',
    {
      componentName: 'LLMConfigDialog',
      initialData: { models: [], source: 'fallback' as const, undescribed: [] },
      enabled: form.provider === 'ollama' && open,
      deps: [form.provider, open],
    }
  );

  // Dynamic voice catalogue for TTS LLM types. Edge / OpenAI / Gemini return
  // curated static lists; ElevenLabs and Fish Audio read the configured
  // account live — Fish Audio with the public voices the instance pins
  // (ADR-345), which the server reads itself.
  const isTts = config?.info.required_kind === 'tts';
  const ttsProvider = resolveTtsProvider(isTts, form.provider);
  // An Ollama voice list is the MODEL's (the server is asked what it names):
  // nothing is listed until a speech model the server holds is chosen.
  const serverSpeechModels = (ollamaData?.models ?? [])
    .filter(model => model.kind === 'tts')
    .map(model => model.model_id);
  const voicesOf = voiceCatalogueRequest(ttsProvider, form.model, serverSpeechModels);
  const {
    data: voicesData,
    loading: voicesLoading,
    refetch: refetchVoices,
  } = useApiQuery<VoicesResponse>('/admin/voice/voices', {
    componentName: 'LLMConfigDialog',
    params: voicesOf ?? { provider: 'edge' },
    enabled: voicesOf !== null && open,
    deps: [voicesOf?.provider, voicesOf?.model, open],
  });

  return {
    ollamaData: ollamaData ?? null,
    ollamaLoading,
    ollamaModels: ollamaData?.models ?? [],
    isTts,
    ttsProvider,
    voicesData: voicesData ?? null,
    voicesLoading,
    refetchVoices,
  };
}

/** The six tunable execution params, in their historical display order:
 * temperature, max_tokens, top_p, frequency/presence penalties, timeout.
 * Slider visibility is model-capability driven. */
function SamplingFields({
  form,
  setForm,
  visibility,
  isModified,
  discoveredWindow,
  outputCap,
  defaults,
  t,
}: {
  form: LLMTypeConfigUpdate;
  setForm: (form: LLMTypeConfigUpdate) => void;
  visibility: SamplingVisibility;
  isModified: (field: keyof LLMTypeConfigUpdate) => boolean;
  /** What the server said about the selected model, when it is an Ollama tag. */
  discoveredWindow?: OllamaModelCapabilities;
  /** The output cap the budget exceeds (`exceededOutputCap`), or null. */
  outputCap: number | null;
  defaults: LLMTypeConfig['defaults'];
  t: TextTranslator;
}) {
  return (
    <>
      {/* Temperature — shown only if the model accepts it (DB-driven). */}
      {visibility.showTemperature && (
        <RangeParam
          labelKey="settings.admin.llmConfig.fields.temperature"
          tooltipKey="settings.admin.llmConfig.tooltips.temperature"
          modified={isModified('temperature')}
          min={0}
          max={2}
          step={0.1}
          fallback={0}
          decimals={1}
          value={form.temperature}
          onChange={v => setForm({ ...form, temperature: v })}
          t={t}
        />
      )}

      <NumberField
        labelKey="settings.admin.llmConfig.fields.maxTokens"
        tooltipKey="settings.admin.llmConfig.tooltips.maxTokens"
        modified={isModified('max_tokens')}
        value={form.max_tokens}
        placeholder={String(defaults.max_tokens)}
        warning={
          outputCap !== null
            ? t('settings.admin.llmConfig.config.maxTokensAboveCap', { cap: outputCap })
            : undefined
        }
        onValueChange={raw => setForm({ ...form, max_tokens: parseInt(raw) || null })}
        t={t}
      />
      <WritingBudgetFields defaults={defaults} form={form} setForm={setForm} t={t} />

      {/* Top P — shown only if the model accepts it (DB-driven). */}
      {visibility.showTopP && (
        <RangeParam
          labelKey="settings.admin.llmConfig.fields.topP"
          tooltipKey="settings.admin.llmConfig.tooltips.topP"
          modified={isModified('top_p')}
          min={0}
          max={1}
          step={0.05}
          fallback={1}
          decimals={2}
          value={form.top_p}
          onChange={v => setForm({ ...form, top_p: v })}
          t={t}
        />
      )}

      {/* Frequency Penalty — shown only if the model accepts it (DB-driven). */}
      {visibility.showFrequencyPenalty && (
        <RangeParam
          labelKey="settings.admin.llmConfig.fields.frequencyPenalty"
          tooltipKey="settings.admin.llmConfig.tooltips.frequencyPenalty"
          modified={isModified('frequency_penalty')}
          min={-2}
          max={2}
          step={0.1}
          fallback={0}
          decimals={1}
          value={form.frequency_penalty}
          onChange={v => setForm({ ...form, frequency_penalty: v })}
          t={t}
        />
      )}

      {/* Presence Penalty — shown only if the model accepts it (DB-driven). */}
      {visibility.showPresencePenalty && (
        <RangeParam
          labelKey="settings.admin.llmConfig.fields.presencePenalty"
          tooltipKey="settings.admin.llmConfig.tooltips.presencePenalty"
          modified={isModified('presence_penalty')}
          min={-2}
          max={2}
          step={0.1}
          fallback={0}
          decimals={1}
          value={form.presence_penalty}
          onChange={v => setForm({ ...form, presence_penalty: v })}
          t={t}
        />
      )}

      <NumberField
        labelKey="settings.admin.llmConfig.fields.timeout"
        tooltipKey="settings.admin.llmConfig.tooltips.timeout"
        modified={isModified('timeout_seconds')}
        value={form.timeout_seconds}
        placeholder={t('settings.admin.llmConfig.fields.timeoutPlaceholder')}
        onValueChange={raw => setForm({ ...form, timeout_seconds: raw ? parseInt(raw) : null })}
        t={t}
      />

      {/* The window THIS slot works with (ADR-278). It replaces an
          instance-wide `OLLAMA_NUM_CTX` that gave a 4 B tag and a 27 B tag the
          same number: set beside the model, two slots on one tag may now
          differ. PRE-FILLED with what the server said — an operator stores a
          value only when they mean to differ, and emptying the field returns
          the slot to the model's own. */}
      <div className="space-y-1">
        <NumberField
          labelKey="settings.admin.llmConfig.fields.contextWindow"
          tooltipKey="settings.admin.llmConfig.tooltips.contextWindow"
          modified={isModified('context_window')}
          value={form.context_window ? toK(form.context_window) : null}
          placeholder={discoveredWindow ? String(toK(discoveredWindow.context_window)) : undefined}
          onValueChange={raw => setForm({ ...form, context_window: fromK(raw) })}
          t={t}
        />
        <p className="text-px-11 text-muted-foreground">
          {discoveredWindow?.max_context_window
            ? t('settings.admin.llmConfig.fields.contextWindowCeiling', {
                max: toK(discoveredWindow.max_context_window),
                requested: toK(discoveredWindow.context_window),
              })
            : t('settings.admin.llmConfig.fields.contextWindowFollowsModel')}
        </p>
        {discoveredWindow && !discoveredWindow.is_cloud && (
          // Said only for a LOCAL tag: the cap protects THIS machine's memory,
          // and there is none of ours to protect on somebody else's.
          <p className="text-px-11 text-warning">
            {t('settings.admin.llmConfig.fields.contextWindowLocalCap')}
          </p>
        )}
      </div>
    </>
  );
}

const WRITING_BUDGET_CONTROLS = {
  writing_input_tokens: 'writingInputTokens',
  writing_framing_tokens: 'writingFramingTokens',
} as const;

function WritingBudgetFields({
  defaults,
  form,
  setForm,
  t,
}: {
  defaults: LLMTypeConfig['defaults'];
  form: LLMTypeConfigUpdate;
  setForm: (form: LLMTypeConfigUpdate) => void;
  t: TextTranslator;
}) {
  const fields = ['writing_input_tokens', 'writing_framing_tokens'] as const;
  return fields.map(field => {
    const inherited = defaults[field];
    if (inherited == null) return null;
    const name = WRITING_BUDGET_CONTROLS[field];
    return (
      <NumberField
        key={field}
        labelKey={`settings.admin.llmConfig.fields.${name}`}
        tooltipKey={`settings.admin.llmConfig.tooltips.${name}`}
        modified={form[field] != null}
        value={form[field]}
        placeholder={String(inherited)}
        onValueChange={raw => setForm({ ...form, [field]: raw ? Number(raw) : null })}
        t={t}
      />
    );
  });
}

function LLMConfigDialog({
  lng,
  config,
  open,
  onClose,
  onSave,
  onReset,
  saving,
  metadata,
  t,
}: {
  lng: BaseSettingsProps['lng'];
  config: LLMTypeConfig | null;
  open: boolean;
  onClose: () => void;
  onSave: (llmType: string, data: LLMTypeConfigUpdate) => Promise<LLMTypeConfig | undefined>;
  onReset: (llmType: string) => Promise<LLMTypeConfig | undefined>;
  saving: boolean;
  metadata: {
    providers: Record<string, ModelCapabilities[]>;
  };
  // Interpolation options are needed by the structured-422 toast
  // (thinkingBudgetBelowFloor carries {{floor}}/{{maxTokens}} from the ctx).
  t: TextTranslator;
}) {
  // Save and Reset share `saving`: only the one pressed says it is on its way.
  const press = usePressedButton<'reset' | 'save'>(saving);
  const [form, setForm] = useState<LLMTypeConfigUpdate>({});
  // Parsed ``provider_config`` JSONB blob — only consumed when the LLM type's
  // required_kind is ``tts``. Stored as an object so the form can bind to
  // nested fields (e.g. ``voice_settings.stability``); serialised back to a
  // JSON string in handleSave().
  const [providerConfig, setProviderConfig] = useState<TTSProviderConfig>({});

  // Populate form when config changes (proper useEffect instead of render-time setState)
  useEffect(() => {
    if (config && open) {
      setForm(formFromConfig(config));
      setProviderConfig(parseProviderConfig(config.effective.provider_config));
    }
  }, [config, open]);

  const handleClose = () => {
    setForm({});
    setProviderConfig({});
    onClose();
  };

  const handleSave = async () => {
    if (!config) return;
    // Save-time coherence first (formForSave): whatever way the form drifted
    // (stale catalogue, free-text model), the reasoning_effort shape is
    // re-proven against the SELECTED model before the diff is built.
    const update = buildConfigUpdate(
      config,
      formForSave(shown, selectedModelCapabilities, Object.keys(metadata.providers).length > 0),
      providerConfig
    );
    try {
      await onSave(config.llm_type, update);
      toast.success(t('settings.admin.llmConfig.config.saved'));
      handleClose();
    } catch (err) {
      const failure = configSaveError(err, t);
      if (failure.description) {
        toast.error(failure.message, { description: failure.description });
      } else {
        toast.error(failure.message);
      }
    }
  };

  const handleReset = async () => {
    if (!config) return;
    try {
      await onReset(config.llm_type);
      toast.success(t('settings.admin.llmConfig.config.reset'));
      handleClose();
    } catch {
      toast.error(t('settings.admin.llmConfig.config.error'));
    }
  };

  const {
    ollamaData,
    ollamaLoading,
    ollamaModels,
    isTts,
    ttsProvider,
    voicesData,
    voicesLoading,
    refetchVoices,
  } = useLlmDialogQueries(config, form, open);

  // Filter models by required_kind + required_capabilities from LLM type config.
  const requiredCaps = config?.info.required_capabilities ?? [];
  const requiredKind = config?.info.required_kind ?? 'chat';
  const availableModels = computeAvailableModels(
    form.provider,
    metadata.providers,
    ollamaModels,
    requiredKind,
    requiredCaps
  );
  // findModelCapabilities also probes the live Ollama catalogue — a dynamic
  // model's capabilities are not in the static metadata.
  // The discovered Ollama tag behind the selected model, when there is one:
  // it carries the window LIA requests today and the model's own ceiling.
  const discoveredWindow = ollamaModels.find(
    (candidate: OllamaModelCapabilities) => candidate.model_id === form.model
  );
  const selectedModelCapabilities = findModelCapabilities(
    metadata.providers,
    ollamaModels,
    form.provider,
    form.model ?? ''
  );
  // What the dialog shows and saves: the form, its reasoning level as the
  // selected model runs it. Derived at every render, so no transition can
  // leave on screen a level that model does not offer.
  const shown = formAsShown(
    form,
    selectedModelCapabilities,
    config?.defaults.reasoning_effort ?? null
  );
  const anthropicThinkingActive = isAnthropicThinkingActive(shown.provider, shown.reasoning_effort);
  const visibility: SamplingVisibility = samplingVisibility(
    selectedModelCapabilities,
    anthropicThinkingActive
  );
  const isModified = (field: keyof LLMTypeConfigUpdate) =>
    config ? isFieldModified(config, shown, field) : false;

  const handleProviderChange = (provider: string) => {
    setForm(formAfterProviderChange(form, provider));
    // Voice IDs and per-provider tuning are provider-scoped — wipe
    // them so the admin can't accidentally save a stale Edge
    // voice_id under an OpenAI override (would crash at synth).
    if (isTts) setProviderConfig({});
  };

  const handleModelChange = (modelId: string) => {
    setForm(formAfterModelChange(form, modelId));
    // On Ollama the voices are the MODEL's: those of the former one are forgotten.
    if (isTts) setProviderConfig(prev => ttsConfigAfterModelChange(ttsProvider, prev));
  };

  const handleReasoningChange = (next: ReasoningEffortValue) => {
    // Enabling Anthropic thinking forces temperature/top_p off
    // (API constraint) — clear them so the saved config is coherent.
    const willThink = isAnthropicThinkingActive(form.provider, next);
    setForm({
      ...form,
      reasoning_effort: next,
      ...(willThink ? { temperature: null, top_p: null } : {}),
    });
  };

  if (!config) return null;

  // Against the budget the save will APPLY and the model being chosen: a value
  // kept from the previous model is flagged the moment the model changes.
  const outputCap = exceededOutputCap(budgetThatApplies(form, config), selectedModelCapabilities);

  return (
    <Dialog open={open} onOpenChange={o => !o && handleClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Settings2 className="h-5 w-5" />
            {config.info.display_name}
          </DialogTitle>
          <DialogDescription>{t(config.info.description_key)}</DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-2 max-h-[60dvh] overflow-y-auto pr-1">
          <ProviderField
            form={form}
            offered={offeredProviders(metadata, requiredKind)}
            modified={isModified('provider')}
            onProviderChange={handleProviderChange}
            t={t}
          />

          <ModelField
            form={form}
            availableModels={availableModels}
            requiredCaps={requiredCaps}
            ollamaLoading={ollamaLoading}
            ollamaData={ollamaData}
            modified={isModified('model')}
            onModelChange={handleModelChange}
            onFreeTextModel={raw =>
              // Free-typed model name (e.g. a dynamic Ollama model): nothing
              // is known of its ladder, so no level is kept. An empty level
              // is the SLOT's default one; a name the catalogue knows is
              // shown serving it (`formAsShown`).
              setForm({ ...form, model: raw, reasoning_effort: null })
            }
            t={t}
          />

          {/* Voice TTS — voice picker + provider-specific tuning. Rendered
              only for the voice_tts LLM type (kind=tts). The voice_id and
              tuning live inside ``provider_config`` JSONB so the per-model
              defaults and overrides survive a provider switch. */}
          {isTts && ttsProvider && (
            <TTSProviderConfigBlock
              lng={lng}
              provider={ttsProvider}
              providerConfig={providerConfig}
              setProviderConfig={setProviderConfig}
              voicesData={voicesData}
              voicesLoading={voicesLoading}
              onPinsChanged={() => void refetchVoices()}
              t={t}
            />
          )}

          {requiredKind === 'decision' ? (
            <NumberField
              labelKey="settings.admin.llmConfig.fields.timeout"
              tooltipKey="settings.admin.llmConfig.tooltips.timeout"
              modified={isModified('timeout_seconds')}
              value={form.timeout_seconds}
              max={5}
              onValueChange={raw =>
                setForm({ ...form, timeout_seconds: raw ? parseInt(raw) : null })
              }
              t={t}
            />
          ) : (
            <SamplingFields
              form={form}
              setForm={setForm}
              visibility={visibility}
              isModified={isModified}
              discoveredWindow={discoveredWindow}
              outputCap={outputCap}
              defaults={config.defaults}
              t={t}
            />
          )}

          {requiredKind !== 'decision' && (
            <ReasoningSection
              form={shown}
              caps={selectedModelCapabilities}
              anthropicThinkingActive={anthropicThinkingActive}
              isModified={isModified}
              onReasoningChange={handleReasoningChange}
              t={t}
            />
          )}
        </div>

        <DialogFooter className="flex justify-between sm:justify-between">
          <Button
            variant="outline"
            size="sm"
            {...press('reset', handleReset, !config.is_overridden)}
          >
            <RotateCcw className="h-3.5 w-3.5 mr-1.5" />
            {t('settings.admin.llmConfig.config.resetButton')}
          </Button>
          <div className="flex gap-2">
            <Button variant="outline" onClick={handleClose}>
              {t('common.cancel')}
            </Button>
            <Button {...press('save', handleSave)}>
              <Save className="h-3.5 w-3.5 mr-1.5" />
              {t('common.save')}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// --- Main Component ---

export default function AdminLLMConfigSection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const {
    configs,
    providers,
    metadata,
    loading,
    updatingConfig,
    updatingKey,
    updateConfig,
    resetConfig,
    updateProviderKey,
    deleteProviderKey,
  } = useLLMConfig();

  const [editingConfig, setEditingConfig] = useState<LLMTypeConfig | null>(null);

  // Group configs by category: the declared ones first, an unknown one last.
  const categories = orderedCategories(configs.map(c => c.info.category));
  const configsByCategory = categories.reduce(
    (acc, cat) => {
      acc[cat] = configs.filter(c => c.info.category === cat);
      return acc;
    },
    {} as Record<string, LLMTypeConfig[]>
  );

  // Only show loading spinner on initial load, not during refetches
  // (refetches set loading=true which would unmount the entire content and cause focus loss)
  const content =
    loading && configs.length === 0 ? (
      <ListSkeleton rows={6} label={t('common.loading')} />
    ) : (
      <div className="space-y-8">
        {/* The providers' keys are set once and seldom opened again: folded, the screen
            starts on the slots (owner, 2026-12-01). The fold says how many are set. */}
        <Disclosure
          icon={Key}
          title={t('settings.admin.llmConfig.providers.title')}
          description={t('settings.admin.llmConfig.providers.description')}
          badge={t('settings.admin.llmConfig.providers.count', {
            configured: providers.filter(p => p.has_db_key).length,
            total: providers.length,
          })}
          // A key being typed survives a fold: closing must not lose it.
          keepMounted
        >
          <div className="space-y-2 pt-1">
            {providers.map(p => (
              <ProviderKeyRow
                key={p.provider}
                provider={p}
                onUpdate={updateProviderKey}
                onDelete={deleteProviderKey}
                updating={updatingKey}
                t={t}
              />
            ))}
          </div>
        </Disclosure>

        {/* LLM Types Section */}
        <div>
          <h3 className="text-sm font-semibold mb-3 flex items-center gap-2">
            <Cpu className="h-4 w-4 text-primary" aria-hidden="true" />
            {t('settings.admin.llmConfig.types.title')}
          </h3>
          <p className="text-xs text-muted-foreground mb-4">
            {t('settings.admin.llmConfig.types.description')}
          </p>

          {categories.map(cat => {
            const catConfigs = configsByCategory[cat];
            if (!catConfigs?.length) return null;
            const CategoryIcon = LLM_CATEGORY_ICONS[cat] ?? Cpu;

            return (
              <section key={cat} aria-labelledby={`llm-category-${cat}`} className="mb-6">
                {/* A rubric is a title of the page: its icon in the theme colour, its
                    count beside it, the rule that carries it to the panel's edge. */}
                <h4
                  id={`llm-category-${cat}`}
                  className="mb-2 flex items-center gap-2 text-sm font-semibold"
                >
                  <CategoryIcon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                  <span className="min-w-0 break-words">
                    {t(`settings.admin.llmConfig.categories.${cat}`)}
                  </span>
                  <span className="text-xs font-normal tabular-nums text-muted-foreground">
                    {catConfigs.length}
                  </span>
                  <HeadingRule />
                </h4>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
                  {catConfigs.map(c => {
                    const modelCapabilities = (metadata.providers[c.effective.provider] ?? []).find(
                      m => m.model_id === c.effective.model
                    );
                    return (
                      <LLMTypeCard
                        key={c.llm_type}
                        config={c}
                        onEdit={setEditingConfig}
                        modelCapabilities={modelCapabilities}
                        t={t}
                      />
                    );
                  })}
                </div>
              </section>
            );
          })}
        </div>

        {/* Edit Dialog */}
        <LLMConfigDialog
          lng={lng}
          config={editingConfig}
          open={!!editingConfig}
          onClose={() => setEditingConfig(null)}
          onSave={updateConfig}
          onReset={resetConfig}
          saving={updatingConfig}
          metadata={metadata}
          t={t}
        />
      </div>
    );

  return (
    <SettingsSection
      value="admin-llm-config"
      title={t('settings.admin.llmConfig.title')}
      description={t('settings.admin.llmConfig.description')}
      icon={Cpu}
    >
      {content}
    </SettingsSection>
  );
}
