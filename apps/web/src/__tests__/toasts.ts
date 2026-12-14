/**
 * Dismiss every toast and wait until sonner has removed them.
 *
 * Sonner removes a dismissed toast from a raw `setTimeout` it never clears
 * (`TIME_BEFORE_UNMOUNT`, 200 ms). Dismissed in an `afterEach` and left running,
 * that timer sets the toaster's state once the test file's jsdom is gone, and
 * Vitest fails the whole run on the unhandled `window is not defined` (CI,
 * 2026-12-14, `PageFreshnessWatch.test.tsx`). Waiting here lets it land while
 * the environment still exists.
 */
import { act, waitFor } from '@testing-library/react';
import { toast } from 'sonner';
import { expect } from 'vitest';

export async function dismissAllToasts(): Promise<void> {
  act(() => {
    toast.dismiss();
  });
  await waitFor(() => expect(document.querySelector('[data-sonner-toast]')).toBeNull());
  // The removal's own render and effects, flushed before the test lets go.
  await act(async () => {});
}
