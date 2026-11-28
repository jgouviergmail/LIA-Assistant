/**
 * PersonalitySelector — animated emoji wiring on the header trigger, and a menu
 * that refuses to open while a choice saves.
 *
 * The hover-to-animate items are exercised in runtime UAT; whether the menu
 * opens is what user-event's pointer and keys tell.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { PersonalitySelector } from '../PersonalitySelector';

const PERSONALITY = {
  id: 'p1',
  code: 'cynic',
  emoji: '😏',
  is_default: true,
  title: 'Cynique',
  description: 'Esprit sarcastique',
};

const mockReturn = {
  personalities: [PERSONALITY],
  currentPersonality: PERSONALITY as typeof PERSONALITY | null,
  currentPersonalityId: 'p1' as string | null,
  loading: false,
  updating: false,
  error: null,
  updatePersonality: vi.fn(),
  refetch: vi.fn(),
};

vi.mock('@/hooks/usePersonality', () => ({
  usePersonality: () => mockReturn,
}));

describe('PersonalitySelector', () => {
  beforeEach(() => {
    mockReturn.loading = false;
    mockReturn.updating = false;
    mockReturn.currentPersonality = PERSONALITY;
  });

  it('always animates the current personality emoji in the header trigger', () => {
    const { container } = render(<PersonalitySelector />);
    const img = container.querySelector('img');
    expect(img).not.toBeNull();
    expect(img?.getAttribute('src')).toBe('/animated-emoji/1f60f.webp');
  });

  it('falls back to the default static glyph when no personality is selected', () => {
    mockReturn.currentPersonality = null;
    const { container } = render(<PersonalitySelector />);
    // Default emoji ⚖️ still goes through AnimatedEmoji (derived codepoint).
    expect(container.querySelector('img')?.getAttribute('src')).toBe(
      '/animated-emoji/2696-fe0f.webp'
    );
  });

  it('renders the loading state without any emoji', () => {
    mockReturn.loading = true;
    const { container } = render(<PersonalitySelector />);
    expect(container.querySelector('img')).toBeNull();
  });

  /**
   * Header reachability (S10): the visible title is hidden below `lg` so the
   * header row fits at tablet widths. An emoji is not an accessible name, so
   * the trigger must carry one explicitly — otherwise the control becomes
   * anonymous to assistive technology on every viewport under 1024 px.
   * The i18n stub echoes keys, so the assertion is on the key, not on the
   * interpolated value.
   */
  it('names the trigger independently of the visible title', () => {
    render(<PersonalitySelector />);
    expect(screen.getByRole('button', { name: 'personality.selector_label' })).toBeInTheDocument();
  });

  /**
   * Owner rule (2026-09-03): the header shows the personality's icon alone at
   * EVERY width — the title lives in the accessible name and in the menu.
   */
  it('shows the icon alone, never the title, at any width', () => {
    render(<PersonalitySelector />);
    const trigger = screen.getByRole('button', { name: 'personality.selector_label' });
    expect(trigger).not.toHaveTextContent('Cynique');
  });

  /** Owner rule (2026-10-31): every icon of the header names itself on hover. */
  it('names the current personality in the tooltip too', () => {
    render(<PersonalitySelector />);
    expect(screen.getByRole('button', { name: 'personality.selector_label' })).toHaveAttribute(
      'title',
      'personality.selector_label'
    );
  });

  /**
   * The menu hands the focus back to its trigger as it closes on the choice
   * being saved: a trigger disabled meanwhile would throw it to <body>.
   */
  it('keeps the trigger focusable and busy while a choice saves', () => {
    const { rerender } = render(<PersonalitySelector />);
    const trigger = screen.getByRole('button', { name: 'personality.selector_label' });
    trigger.focus();

    mockReturn.updating = true;
    rerender(<PersonalitySelector />);

    expect(screen.getByRole('button', { name: 'personality.selector_label' })).toBe(trigger);
    expect(trigger).toHaveFocus();
    expect(trigger).not.toBeDisabled();
    expect(trigger).toHaveAttribute('aria-disabled', 'true');
    expect(trigger).toHaveAttribute('aria-busy', 'true');
  });

  it('refuses to open its menu while a choice saves, by pointer and by key', async () => {
    mockReturn.updating = true;
    const user = userEvent.setup();
    render(<PersonalitySelector />);
    const trigger = screen.getByRole('button', { name: 'personality.selector_label' });

    await user.click(trigger);
    expect(screen.queryByRole('menu')).toBeNull();
    trigger.focus();
    for (const key of ['{Enter}', ' ', '{ArrowDown}']) {
      await user.keyboard(key);
      expect(screen.queryByRole('menu')).toBeNull();
    }
    expect(trigger).toHaveFocus();
  });

  it('opens its menu once the choice is kept', async () => {
    const user = userEvent.setup();
    render(<PersonalitySelector />);

    await user.click(screen.getByRole('button', { name: 'personality.selector_label' }));

    expect(await screen.findByRole('menu')).toBeInTheDocument();
  });

  it('names the trigger while loading, when no title exists at all', () => {
    mockReturn.loading = true;
    render(<PersonalitySelector />);
    expect(screen.getByRole('button', { name: 'common.loading' })).toBeInTheDocument();
  });
});
