/**
 * The model form's tool capacity (ADR-404): deferred loading offered only where
 * LIA can use it (the API refuses it elsewhere), and the eager ceiling as a
 * number whose empty value means "no known ceiling".
 */

import { useState } from 'react';
import { describe, it, expect } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import type { LLMProviderName } from '@/lib/actions/settings-actions';

import { ToolCapacityFields } from '../AdminLLMToolCapacityFields';
import type { ModelPricingFormData } from '../admin-llm-pricing-helpers';

const PREFIX = 'settings.admin.llm.modal';

function formOf(over: Partial<ModelPricingFormData> = {}): ModelPricingFormData {
  return {
    provider: 'openai',
    model_name: 'm',
    max_input_tokens: 1000,
    max_output_tokens: 100,
    supports_tools: true,
    supports_structured_output: true,
    supports_strict_mode: false,
    supports_streaming: true,
    supports_vision: false,
    supports_deferred_tools: false,
    max_tools: '',
    kind: 'chat',
    is_reasoning_model: false,
    reasoning_enum_values_csv: '',
    reasoning_doc_i18n_key: '',
    supports_temperature: true,
    supports_top_p: true,
    supports_frequency_penalty: true,
    supports_presence_penalty: true,
    pricing_unit: 'per_1m_tokens',
    input_unit_price: '1',
    cached_input_unit_price: null,
    output_unit_price: '2',
    audio_input_unit_price: '',
    audio_output_unit_price: '',
    video_input_unit_price: '',
    time_slots_enabled: false,
    time_slots: [],
    ...over,
  };
}

function Harness({ initial }: { initial: ModelPricingFormData }) {
  const [formData, setFormData] = useState(initial);
  return (
    <>
      <ToolCapacityFields formData={formData} setFormData={setFormData} t={key => key} />
      <output data-testid="state">{JSON.stringify(formData)}</output>
    </>
  );
}

function state(): ModelPricingFormData {
  return JSON.parse(screen.getByTestId('state').textContent ?? '{}') as ModelPricingFormData;
}

describe('ToolCapacityFields', () => {
  it.each<LLMProviderName>(['openai', 'anthropic'])(
    'lets a tool-calling %s model declare deferred loading',
    async provider => {
      const { user } = renderWithProviders(<Harness initial={formOf({ provider })} />);
      const toggle = screen.getByRole('switch', {
        name: `${PREFIX}.supports_deferred_tools_label`,
      });

      expect(toggle).toBeEnabled();
      expect(toggle).toHaveAccessibleDescription(`${PREFIX}.supports_deferred_tools_hint`);
      await user.click(toggle);
      expect(state().supports_deferred_tools).toBe(true);
    }
  );

  it.each<[string, Partial<ModelPricingFormData>]>([
    ['a provider LIA has no mechanism for', { provider: 'gemini', supports_deferred_tools: true }],
    ['a model that calls no tool', { supports_tools: false, supports_deferred_tools: true }],
  ])('refuses it for %s, unchecked, and says why', (_case, over) => {
    renderWithProviders(<Harness initial={formOf(over)} />);
    const toggle = screen.getByRole('switch', { name: `${PREFIX}.supports_deferred_tools_label` });

    expect(toggle).toBeDisabled();
    expect(toggle).not.toBeChecked();
    expect(toggle).toHaveAccessibleDescription(`${PREFIX}.supports_deferred_tools_unavailable`);
  });

  it('edits the ceiling as typed, empty meaning no known ceiling', async () => {
    const { user } = renderWithProviders(<Harness initial={formOf({ max_tools: '128' })} />);
    const field = screen.getByRole('spinbutton', { name: `${PREFIX}.max_tools_label` });

    expect(field).toHaveValue(128);
    expect(field).toHaveAccessibleDescription(`${PREFIX}.max_tools_hint`);
    await user.clear(field);
    expect(state().max_tools).toBe('');
    await user.type(field, '64');
    expect(state().max_tools).toBe('64');
  });
});
