/**
 * A toast a test leaves behind is removed before the test lets go (`setup.ts`).
 *
 * Sonner removes a dismissed toast from a raw timer it never clears; one left
 * running past its file's jsdom set state with no `window` and failed a whole CI
 * run on an unhandled `window is not defined` (2026-12-14). This file dismisses a
 * toast and ends at once, then simulates the environment's teardown in `afterAll`,
 * which runs after every `afterEach`: no window for longer than sonner's removal
 * delay. Without the shared `afterEach`, the removal timer fires in that gap and
 * the run reports the unhandled error.
 */
import { act, render, screen } from '@testing-library/react';
import { toast } from 'sonner';
import { afterAll, expect, it } from 'vitest';

import { Toaster } from '@/components/ui/toaster';

afterAll(async () => {
  const holder = globalThis as { window?: unknown };
  const saved = holder.window;
  delete holder.window;
  await new Promise(resolve => setTimeout(resolve, 400));
  holder.window = saved;
});

it('dismisses a toast and lets go at once', async () => {
  render(<Toaster />);
  act(() => {
    toast('left behind');
  });
  await screen.findByText('left behind');
  act(() => {
    toast.dismiss();
  });
  // The removal timer has only started: the shared afterEach must let it land.
  expect(document.querySelector('[data-sonner-toast]')).not.toBeNull();
});
