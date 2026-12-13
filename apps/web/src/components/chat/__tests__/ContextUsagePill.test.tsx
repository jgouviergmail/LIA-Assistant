/**
 * ContextUsagePill — render tests.
 */

import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';

import { ContextUsagePill } from '../ContextUsagePill';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts
        ? `${key}|${Object.entries(opts)
            .map(([k, v]) => `${k}=${v}`)
            .join('|')}`
        : key,
    // The hook's public shape: the language the pill formats its counts in.
    i18n: { language: 'fr' },
  }),
}));

/** The gauge arc — the only part that carries the consumption colour. */
function ring(): Element {
  const arcs = document.querySelectorAll('[data-testid="context-usage-pill"] circle');
  // Two circles: the neutral track, then the progress arc drawn over it.
  return arcs[1];
}

describe('ContextUsagePill', () => {
  // Owner rule 2026-08-07: the badge wears the SAME chrome as its neighbour,
  // the knowledge badge (`ActiveSpacesIndicator`) — neutral background, neutral
  // border, neutral text. A row of header badges where one changes colour as a
  // conversation grows reads as an alert; the gauge already says the same thing
  // with far less noise, so the colour lives there and nowhere else.
  describe('the chrome stays neutral, like the knowledge badge next to it', () => {
    const NEUTRAL = ['bg-muted/50', 'border-border', 'text-muted-foreground'];

    it.each([
      ['under 50 %', 0.25],
      ['between 50 % and 75 %', 0.6],
      ['between 75 % and 90 %', 0.8],
      ['above 90 %', 0.95],
    ])('keeps the same chrome %s', (_label, ratio) => {
      render(<ContextUsagePill usage={{ tokens: 5_000, threshold: 20_000, ratio }} />);

      const pill = screen.getByTestId('context-usage-pill');

      // Whole classes: `border-border` must not pass for a dimmed `border-border/60`.
      const classes = pill.className.split(/\s+/);
      for (const token of NEUTRAL) expect(classes).toContain(token);
      expect(pill.className).not.toMatch(/bg-(green|amber|orange|rose)-/);
      expect(pill.className).not.toMatch(/border-(green|amber|orange|rose)-/);
    });

    it('never tints the percentage text either', () => {
      render(<ContextUsagePill usage={{ tokens: 19_000, threshold: 20_000, ratio: 0.95 }} />);

      const label = screen.getByText('95%');

      expect(label.className).toContain('text-muted-foreground');
      expect(label.className).not.toMatch(/text-(green|amber|orange|rose)-/);
    });
  });

  describe('the gauge carries the consumption colour', () => {
    it.each([
      ['green', 0.25, 'stroke-green-500'],
      ['amber', 0.6, 'stroke-amber-500'],
      ['orange', 0.8, 'stroke-orange-500'],
      ['rose', 0.95, 'stroke-rose-500'],
    ])('draws the arc %s', (_name, ratio, expected) => {
      render(<ContextUsagePill usage={{ tokens: 5_000, threshold: 20_000, ratio }} />);

      expect(ring().getAttribute('class')).toContain(expected);
    });

    it('leaves the track neutral so only the filled part speaks', () => {
      render(<ContextUsagePill usage={{ tokens: 19_000, threshold: 20_000, ratio: 0.95 }} />);

      const track = document.querySelectorAll('[data-testid="context-usage-pill"] circle')[0];

      expect(track.getAttribute('class')).toContain('text-muted-foreground');
    });
  });

  it('still shows the percentage it always showed', () => {
    render(<ContextUsagePill usage={{ tokens: 5_000, threshold: 20_000, ratio: 0.25 }} />);

    expect(screen.getByTestId('context-usage-pill').textContent).toContain('25%');
  });

  it('shows the tooltip when clicked', () => {
    render(<ContextUsagePill usage={{ tokens: 12_800, threshold: 51_200, ratio: 0.25 }} />);
    expect(screen.queryByRole('tooltip')).toBeNull();
    fireEvent.click(screen.getByTestId('context-usage-pill'));
    const tooltip = screen.getByRole('tooltip');
    expect(tooltip.textContent).toContain('chat.context_usage.tooltip_compact');
    expect(tooltip.textContent).toContain('percent=25');
  });

  describe('how the panel opens and closes', () => {
    const usage = { tokens: 12_800, threshold: 51_200, ratio: 0.25 };
    const root = () => screen.getByTestId('context-usage-pill').parentElement as HTMLElement;

    it('opens on a mouse hover and closes when the mouse leaves', () => {
      render(<ContextUsagePill usage={usage} />);
      fireEvent.pointerEnter(root(), { pointerType: 'mouse' });
      expect(screen.getByRole('tooltip')).toBeInTheDocument();
      fireEvent.pointerLeave(root(), { pointerType: 'mouse' });
      expect(screen.queryByRole('tooltip')).toBeNull();
    });

    it('a finger opens it with its tap: the hover a tap reports never toggles it back shut', () => {
      render(<ContextUsagePill usage={usage} />);
      // What a phone sends for one tap: a touch hover, then the click.
      fireEvent.pointerEnter(root(), { pointerType: 'touch' });
      expect(screen.queryByRole('tooltip')).toBeNull();
      fireEvent.click(screen.getByTestId('context-usage-pill'));
      expect(screen.getByRole('tooltip')).toBeInTheDocument();
      // A finger lifted reports a leave: the panel stays for the reader.
      fireEvent.pointerLeave(root(), { pointerType: 'touch' });
      expect(screen.getByRole('tooltip')).toBeInTheDocument();
    });

    it('a second tap on the pill closes it', () => {
      render(<ContextUsagePill usage={usage} />);
      fireEvent.click(screen.getByTestId('context-usage-pill'));
      fireEvent.click(screen.getByTestId('context-usage-pill'));
      expect(screen.queryByRole('tooltip')).toBeNull();
    });

    it('a tap elsewhere closes it, a tap on the panel keeps it', () => {
      render(
        <div>
          <ContextUsagePill usage={usage} />
          <p>elsewhere</p>
        </div>
      );
      fireEvent.click(screen.getByTestId('context-usage-pill'));
      fireEvent.pointerDown(screen.getByRole('tooltip'), { pointerType: 'touch' });
      expect(screen.getByRole('tooltip')).toBeInTheDocument();
      fireEvent.pointerDown(screen.getByText('elsewhere'), { pointerType: 'touch' });
      expect(screen.queryByRole('tooltip')).toBeNull();
    });

    it('Escape closes it', () => {
      render(<ContextUsagePill usage={usage} />);
      fireEvent.click(screen.getByTestId('context-usage-pill'));
      fireEvent.keyDown(document, { key: 'Escape' });
      expect(screen.queryByRole('tooltip')).toBeNull();
    });

    it('is never laid against the pill: the pill is not positioned, the panel centred', () => {
      // The panel stands against the header's root, centred in the discussion
      // (its geometry is proven in a browser: chat-header-reachability.spec.ts).
      render(<ContextUsagePill usage={usage} />);
      fireEvent.click(screen.getByTestId('context-usage-pill'));
      expect(root().className).not.toMatch(/\b(relative|absolute|fixed|sticky)\b/);
      const panel = screen.getByRole('tooltip');
      expect(panel.className).toContain('left-1/2');
      expect(panel.className).toContain('-translate-x-1/2');
      expect(panel.className).not.toMatch(/\bright-0\b/);
    });
  });

  it('uses an aria-label carrying the long tooltip text for accessibility', () => {
    render(<ContextUsagePill usage={{ tokens: 12_800, threshold: 51_200, ratio: 0.25 }} />);
    const pill = screen.getByTestId('context-usage-pill');
    const label = pill.getAttribute('aria-label') ?? '';
    expect(label).toContain('chat.context_usage.tooltip');
    // Written in the app's language (French here), never the machine's: the
    // separator no longer depends on where the test runs.
    expect(label).toContain('tokens=12 800');
    expect(label).toContain('threshold=51 200');
    expect(label).toContain('percent=25');
  });

  it('clamps the badge label to 100 % when the backend reports overshoot, but keeps the real ratio in the tooltip', () => {
    // 31_000 / 20_000 = 1.55, the reducer clamps this to 1.5 (ratio).
    render(<ContextUsagePill usage={{ tokens: 31_000, threshold: 20_000, ratio: 1.5 }} />);
    const pill = screen.getByTestId('context-usage-pill');
    // Inline label is clamped to 100 % so the badge never shows nonsensical
    // values like "150%".
    expect(pill.textContent).toContain('100%');
    expect(pill.textContent).not.toContain('150%');
    // The aria-label / tooltip route uses the overflow phrasing AND keeps
    // the real percent so the user can still see the actual ratio on hover.
    const label = pill.getAttribute('aria-label') ?? '';
    expect(label).toContain('chat.context_usage.tooltip_overflow');
    expect(label).toContain('percent=150');
  });

  // QW-12: the conversation-totals banner folded into the pill tooltip — one
  // economic surface instead of two. The totals block only exists when the
  // page passes `totals` (tokens_display_enabled gating stays page-side).
  describe('conversation totals in the tooltip', () => {
    const totals = {
      tokensIn: 1_200,
      tokensOut: 800,
      tokensCache: 500,
      googleApiRequests: 3,
      costEur: 0.42,
      userMessageCount: 7,
    };

    it('renders the totals block when totals are provided', () => {
      render(
        <ContextUsagePill
          usage={{ tokens: 5_000, threshold: 20_000, ratio: 0.25 }}
          totals={totals}
        />
      );
      fireEvent.click(screen.getByTestId('context-usage-pill'));

      const block = screen.getByTestId('context-usage-totals');
      // 1200 + 800 + 500 = 2500 TOTAL, then the per-bucket figures.
      expect(block.textContent).toMatch(/2.?500/);
      expect(block.textContent).toContain('IN');
      expect(block.textContent).toContain('OUT');
      expect(block.textContent).toContain('CACHE');
      expect(block.textContent).toContain('GOOGLE');
      expect(block.textContent).toContain('chat.page.message_plural');
      expect(block.textContent).toContain('0,42');
    });

    it('renders no totals block without totals', () => {
      render(<ContextUsagePill usage={{ tokens: 5_000, threshold: 20_000, ratio: 0.25 }} />);
      fireEvent.click(screen.getByTestId('context-usage-pill'));

      expect(screen.getByRole('tooltip')).toBeTruthy();
      expect(screen.queryByTestId('context-usage-totals')).toBeNull();
    });

    it('uses the singular message label for a single message', () => {
      render(
        <ContextUsagePill
          usage={{ tokens: 5_000, threshold: 20_000, ratio: 0.25 }}
          totals={{ ...totals, userMessageCount: 1 }}
        />
      );
      fireEvent.click(screen.getByTestId('context-usage-pill'));

      const block = screen.getByTestId('context-usage-totals');
      expect(block.textContent).toContain('chat.page.message');
      expect(block.textContent).not.toContain('chat.page.message_plural');
    });
  });
});
