import { Bell } from '@/lib/icons';
import { vi, it, expect } from 'vitest';
import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { HubSection, type HubSectionProps } from '../HubSection';

const props: HubSectionProps = {
  icon: Bell,
  title: 'Rappels',
  subtitle: 'À venir',
  emptyLabel: 'Aucun rappel',
  errorLabel: 'Chargement impossible',
  total: 12,
  page: 1,
  totalPages: 2,
  onPageChange: vi.fn(),
  firstLoad: false,
  loading: false,
  error: null,
  isEmpty: false,
  onOpenChange: vi.fn(),
  children: <button>Action conservée</button>,
};

it('keeps the page controls after its entries', async () => {
  const { user } = renderWithProviders(<HubSection {...props} />);
  await user.click(screen.getByText('Rappels'));
  const entry = screen.getByRole('button', { name: 'Action conservée' });
  const pagination = screen.getByRole('navigation');
  expect(entry.compareDocumentPosition(pagination) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

it('keeps received entries and focus when a refresh fails, with an additive alert', async () => {
  const { user, rerender } = renderWithProviders(<HubSection {...props} />);
  await user.click(screen.getByText('Rappels'));
  const entry = screen.getByRole('button', { name: 'Action conservée' });
  entry.focus();
  rerender(<HubSection {...props} error={new Error('offline')} />);
  expect(screen.getByRole('alert')).toHaveTextContent('Chargement impossible');
  expect(screen.getByRole('button', { name: 'Action conservée' })).toBe(entry);
  expect(entry).toHaveFocus();
});

it('keeps the retry focused and asks once while it reads again', async () => {
  const onRetry = vi.fn();
  const failed: HubSectionProps = { ...props, error: new Error('offline'), onRetry };
  const { user, rerender } = renderWithProviders(<HubSection {...failed} />);
  await user.click(screen.getByText('Rappels'));
  const retry = screen.getByRole('button', { name: 'common.retry' });
  await user.click(retry);
  expect(onRetry).toHaveBeenCalledTimes(1);

  rerender(<HubSection {...failed} loading />);

  // Busy, never disabled: the button pressed keeps the keyboard.
  expect(screen.getByRole('button', { name: 'common.retry' })).toBe(retry);
  expect(retry).toHaveFocus();
  expect(retry).not.toBeDisabled();
  expect(retry).toHaveAttribute('aria-busy', 'true');
  await user.click(retry);
  expect(onRetry).toHaveBeenCalledTimes(1);
});

it('hands the keyboard its retry held to the section once the read lands', async () => {
  const onRetry = vi.fn();
  const failed: HubSectionProps = { ...props, error: new Error('offline'), onRetry };
  const { user, rerender } = renderWithProviders(<HubSection {...failed} />);
  await user.click(screen.getByText('Rappels'));
  await user.click(screen.getByRole('button', { name: 'common.retry' }));

  // The read landed: the failure, and its Retry, leave.
  rerender(<HubSection {...props} onRetry={onRetry} />);
  await new Promise(resolve => setTimeout(resolve, 0));

  expect(screen.queryByRole('button', { name: 'common.retry' })).toBeNull();
  expect(document.body).not.toHaveFocus();
});

it('distinguishes an initial failure from an empty list', async () => {
  const { user } = renderWithProviders(
    <HubSection {...props} isEmpty error={new Error('offline')} />
  );
  await user.click(screen.getByText('Rappels'));
  expect(screen.getByRole('alert')).toHaveTextContent('Chargement impossible');
  expect(screen.queryByText('Aucun rappel')).not.toBeInTheDocument();
});
