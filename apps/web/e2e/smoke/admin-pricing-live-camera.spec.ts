/**
 * The camera price of a live model in the admin pricing modal (ADR-299 amendment 2026-12-18).
 *
 * A live model is offered the person's camera where its vision capability says it sees, at
 * the rate its tariff states in its own unit — here a minute of shared video. The cell is
 * required while the model sees (its vendor's price, never a free camera by default) and
 * optional once it does not (left empty, the section states 0). The capability's label
 * names the camera, at a desktop width and on a phone.
 */

import { test, expect, type MockRoute } from '../fixtures';

const liveModel = {
  id: '3f1d9b2a-0000-4000-8000-000000000124',
  provider: 'openai',
  model_name: 'gpt-live-1.2',
  max_input_tokens: 8192,
  max_output_tokens: 4096,
  supports_tools: true,
  supports_structured_output: false,
  supports_strict_mode: false,
  supports_streaming: true,
  supports_vision: true,
  is_reasoning_model: false,
  kind: 'realtime',
  reasoning_enum_values: null,
  reasoning_doc_i18n_key: null,
  supports_temperature: false,
  supports_top_p: false,
  supports_frequency_penalty: false,
  supports_presence_penalty: false,
  pricing_unit: 'per_audio_minute',
  input_unit_price: '0.050000',
  cached_input_unit_price: null,
  output_unit_price: '0.000000',
  audio_input_unit_price: null,
  audio_output_unit_price: null,
  video_input_unit_price: '0.020000',
  time_slots: null,
  effective_from: '2026-12-18T00:00:00Z',
  is_active: true,
};

const routes: MockRoute[] = [
  {
    url: '**/api/v1/admin/llm/pricing?*',
    method: 'GET',
    json: { total: 1, page: 1, page_size: 20, total_pages: 1, models: [liveModel] },
  },
  {
    url: '**/api/v1/admin/llm/reasoning-family*',
    method: 'GET',
    json: {
      reasoning_family: 'openai_live',
      reasoning_levels: [],
      reasoning_can_disable: false,
      reasoning_supports_budget: false,
      reasoning_budget_range: null,
      source: 'family',
    },
  },
];

const VISION = "Supports vision (image input; a live model's camera)";

async function openTheLiveModel(
  page: import('@playwright/test').Page
): Promise<import('@playwright/test').Locator> {
  await page.goto('/en/dashboard/settings?section=admin-llm-pricing');
  await expect(page.getByRole('cell', { name: 'gpt-live-1.2' })).toBeVisible();
  await page.getByRole('button', { name: 'Edit' }).first().click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  return dialog;
}

test.describe('admin pricing: a live model’s camera (superuser)', () => {
  test('the price is required while the model sees, optional once it does not', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate({ is_superuser: true });
    await mockApi(routes);
    const dialog = await openTheLiveModel(page);

    const vision = dialog.getByRole('switch', { name: VISION });
    await expect(vision).toBeChecked();
    const camera = dialog.getByRole('spinbutton', { name: /camera|video/i });
    await expect(camera).toHaveValue('0.020000');
    await expect(camera).toHaveAttribute('required', '');
    // The label says so: never « Optional » on a price the form requires.
    await expect(dialog.getByText('Image and video input price - Required')).toBeVisible();
    await dialog.screenshot({ path: testInfo.outputPath('live-camera-desktop.png') });

    await vision.click();
    await expect(vision).not.toBeChecked();
    await expect(camera).not.toHaveAttribute('required', '');
    await expect(dialog.getByText('Image and video input price - Optional')).toBeVisible();
  });

  test('the vision capability names the camera on a phone, with no horizontal scroll', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate({ is_superuser: true });
    await mockApi(routes);
    const dialog = await openTheLiveModel(page);
    await page.setViewportSize({ width: 390, height: 844 });

    const vision = dialog.getByRole('switch', { name: VISION });
    await vision.scrollIntoViewIfNeeded();
    await expect(vision).toBeInViewport();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await page.screenshot({ path: testInfo.outputPath('live-camera-phone.png') });
  });
});
