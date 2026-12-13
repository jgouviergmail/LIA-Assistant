'use client';

import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { providerDefersTools } from '@/lib/llm-tool-deferral';
import type { TextTranslator } from '@/i18n/types';

import type { ModelPricingFormData } from './admin-llm-pricing-helpers';

interface ToolCapacityFieldsProps {
  formData: ModelPricingFormData;
  setFormData: React.Dispatch<React.SetStateAction<ModelPricingFormData>>;
  t: TextTranslator;
}

const PREFIX = 'settings.admin.llm.modal';

/**
 * How many tools a model takes (ADR-404), in the model form's capabilities.
 *
 * Deferred tool loading is offered only where LIA can use it — a tool-calling
 * model of a provider LIA has a mechanism for — because the API refuses it
 * elsewhere: the switch is then disabled (nothing to change) and says why. The
 * ceiling is a number of tools; empty means no known ceiling.
 */
export function ToolCapacityFields({ formData, setFormData, t }: ToolCapacityFieldsProps) {
  const deferrable = formData.supports_tools && providerDefersTools(formData.provider);
  const deferralHint = deferrable
    ? `${PREFIX}.supports_deferred_tools_hint`
    : `${PREFIX}.supports_deferred_tools_unavailable`;

  return (
    <div className="space-y-3 border-t pt-3">
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-1">
          <label htmlFor="supports_deferred_tools" className="text-sm text-foreground">
            {t(`${PREFIX}.supports_deferred_tools_label`)}
          </label>
          <p id="supports-deferred-tools-hint" className="text-xs text-muted-foreground">
            {t(deferralHint)}
          </p>
        </div>
        <Switch
          id="supports_deferred_tools"
          checked={deferrable && formData.supports_deferred_tools}
          disabled={!deferrable}
          aria-describedby="supports-deferred-tools-hint"
          onCheckedChange={value => setFormData({ ...formData, supports_deferred_tools: value })}
        />
      </div>
      <div className="space-y-3">
        <label htmlFor="max-tools" className="block text-sm font-medium text-foreground">
          {t(`${PREFIX}.max_tools_label`)}
        </label>
        {/* Wide enough for the longest placeholder at a touch screen's 16 px (« Aucune limite »). */}
        <div className="w-40">
          <Input
            id="max-tools"
            type="number"
            min="1"
            step="1"
            inputMode="numeric"
            className="w-full"
            value={formData.max_tools}
            placeholder={t(`${PREFIX}.max_tools_placeholder`)}
            aria-describedby="max-tools-hint"
            onChange={event => setFormData({ ...formData, max_tools: event.target.value })}
          />
        </div>
        <p id="max-tools-hint" className="text-xs text-muted-foreground">
          {t(`${PREFIX}.max_tools_hint`)}
        </p>
      </div>
    </div>
  );
}
