import { afterEach, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { WorldProof } from '../WorldProof';

const mutation = vi.hoisted(() => ({ loading: false, mutate: vi.fn() }));
vi.mock('@/hooks/useApiQuery', () => ({ useApiQuery: () => ({ data: undefined }) }));
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: () => ({ mutate: mutation.mutate, loading: mutation.loading, error: null }),
}));
vi.mock('../WorldShared', () => ({ WorldShared: () => null }));
vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
afterEach(() => {
  vi.restoreAllMocks();
  mutation.mutate.mockClear();
  mutation.loading = false;
});

it('uses the application language names even when an engine supplies different Intl display text', () => {
  const unstable = vi
    .spyOn(Intl.DisplayNames.prototype, 'of')
    .mockReturnValue('ENGINE-SPECIFIC-LABEL');
  render(<WorldProof lng="it" />);
  expect(screen.getAllByRole('button', { name: /Français/ })).toHaveLength(2);
  expect(screen.queryByText(/ENGINE-SPECIFIC/)).not.toBeInTheDocument();
  expect(unstable).not.toHaveBeenCalled();
});

it('keeps the pressed account focused while its session opens, and opens one at a time', () => {
  mutation.mutate.mockReturnValue(new Promise(() => undefined));
  const view = render(<WorldProof lng="en" />);
  const [account, other] = screen.getAllByRole('button', { name: /Français/ });
  account.focus();
  fireEvent.click(account);
  expect(mutation.mutate).toHaveBeenCalledOnce();
  mutation.loading = true;
  view.rerender(<WorldProof lng="en" />);
  // Busy, never disabled: a control disabled under the focus drops it to <body>. Only the
  // pressed account says its session is opening; the others refuse meanwhile.
  expect(account).toHaveAttribute('aria-busy', 'true');
  expect(other).not.toHaveAttribute('aria-busy');
  expect(other).toHaveAttribute('aria-disabled', 'true');
  expect(account).not.toBeDisabled();
  expect(account).toHaveFocus();
  fireEvent.click(other);
  expect(mutation.mutate).toHaveBeenCalledOnce();
});
