/**
 * CodeBlock — renders the code (plain fallback for an unknown language) and the
 * copy-to-clipboard action (success + failure).
 *
 * `renderWithProviders` runs `userEvent.setup()`, which installs its own
 * `navigator.clipboard` stub — so the clipboard spy is taken AFTER render.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';

const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));

import { CodeBlock, COLOURED_MAX_CHARS } from '../CodeBlock';

function spyClipboard() {
  if (!navigator.clipboard) {
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: () => Promise.resolve() },
      configurable: true,
      writable: true,
    });
  }
  return vi.spyOn(navigator.clipboard, 'writeText');
}

beforeEach(() => vi.clearAllMocks());

describe('CodeBlock', () => {
  it('renders the language label and the code content', () => {
    renderWithProviders(<CodeBlock language="text">const a = 1;</CodeBlock>);
    expect(screen.getByText('text')).toBeInTheDocument();
    expect(screen.getByText('const a = 1;')).toBeInTheDocument();
  });

  it('draws a very long text uncoloured, and whole', async () => {
    // A page that carries its data: coloured, its half-megabyte froze the tab for seconds.
    const long = `[${'{"amount":"16,28"},'.repeat(COLOURED_MAX_CHARS / 18)}{}]`;
    expect(long.length).toBeGreaterThan(COLOURED_MAX_CHARS);

    renderWithProviders(
      <>
        <CodeBlock language="json">{'{"amount": "14,5"}'}</CodeBlock>
        <CodeBlock language="json">{long}</CodeBlock>
      </>
    );
    const [short, whole] = document.querySelectorAll('[data-code-block]');

    // The two share the language and the theme: once the first is coloured, both could be.
    await waitFor(() => expect(short.querySelectorAll('.token').length).toBeGreaterThan(0));
    expect(whole.querySelectorAll('.token')).toHaveLength(0);
    expect(whole.querySelector('code')?.textContent).toBe(long);
  });

  it('copies the code to the clipboard and toasts success', async () => {
    const { user } = renderWithProviders(<CodeBlock language="text">copy me</CodeBlock>);
    const writeText = spyClipboard().mockResolvedValue(undefined);
    await user.click(screen.getByRole('button', { name: 'chat.code.copy' }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith('copy me'));
    await waitFor(() => expect(toast.success).toHaveBeenCalledTimes(1));
  });

  it('toasts an error when the clipboard write fails', async () => {
    const { user } = renderWithProviders(<CodeBlock language="text">copy me</CodeBlock>);
    // Throw synchronously (not a floating rejected promise) so vitest's
    // unhandled-rejection detector can never race the component's try/catch.
    spyClipboard().mockImplementation(() => {
      throw new Error('denied');
    });
    await user.click(screen.getByRole('button', { name: 'chat.code.copy' }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(1));
  });
});
