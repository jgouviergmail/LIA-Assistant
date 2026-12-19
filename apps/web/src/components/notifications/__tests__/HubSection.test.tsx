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

it('says, folded, how many of its entries are dated today (owner request 2026-12-18)', () => {
  renderWithProviders(<HubSection {...props} today={3} />);

  // In the summary itself: chosen from while folded, like the total.
  const summary = screen.getByText('Rappels').closest('summary');
  expect(summary).toHaveTextContent('notifications_hub.today_count');
});

it('shows the day as a number alone, in the solid accent, just before the total', () => {
  renderWithProviders(<HubSection {...props} today={3} />);

  // Heard as the whole phrase, seen as the number: the pill holds both.
  const pill = screen.getByText('notifications_hub.today_count').parentElement;
  expect(screen.getByText('notifications_hub.today_count')).toHaveClass('sr-only');
  expect(pill).toContainElement(screen.getByText('3'));
  expect(screen.getByText('3')).toHaveAttribute('aria-hidden', 'true');
  // The theme's accent, FILLED beside the tinted total: green is a state's (owner
  // choice 2026-12-18), and density, not a new hue, tells the two figures apart.
  expect(pill).toHaveClass('bg-primary', 'text-primary-foreground');
  expect(pill?.className).not.toMatch(/success/);
  const total = screen.getByText('12');
  expect(pill?.compareDocumentPosition(total)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
});

it('says its total in words, so two figures side by side are never confused', () => {
  const { rerender } = renderWithProviders(<HubSection {...props} today={3} />);

  const total = screen.getByText('12');
  expect(total).toHaveAttribute('aria-hidden', 'true');
  expect(total.parentElement).toContainElement(screen.getByText('notifications_hub.total_count'));

  // Not known yet: no phrase claims a count nobody read.
  rerender(<HubSection {...props} total={undefined} />);
  expect(screen.getByText('—')).toBeInTheDocument();
  expect(screen.queryByText('notifications_hub.total_count')).toBeNull();
});

it('marks only a day with something, and says nothing while the day is unknown', () => {
  // Owner request 2026-12-18: the badge is there only when something is dated today,
  // so its presence alone tells the sections apart at a glance.
  const { rerender } = renderWithProviders(<HubSection {...props} today={0} />);
  expect(screen.queryByText('notifications_hub.today_count')).toBeNull();
  // The total is still said: only the day's badge steps aside.
  expect(screen.getByText('notifications_hub.total_count')).toBeInTheDocument();

  rerender(<HubSection {...props} today={undefined} />);
  expect(screen.queryByText('notifications_hub.today_count')).toBeNull();

  rerender(<HubSection {...props} today={1} />);
  expect(screen.getByText('notifications_hub.today_count')).toBeInTheDocument();
});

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
