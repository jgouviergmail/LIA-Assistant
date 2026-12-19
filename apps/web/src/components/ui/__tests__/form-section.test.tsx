/**
 * `FormSection` — a named group of fields, with the theme icon its title owes.
 *
 * Two things it must do, and one it must not:
 *
 * - name the GROUP, not just draw a heading: a `fieldset`/`legend` pair makes
 *   the fields inside it a group assistive technology can announce, which is
 *   what a bare styled `<div>` cannot do;
 * - keep the icon decorative — it repeats the title, and announcing it twice
 *   is noise;
 * - never resolve a string itself. The primitive takes its title as a prop:
 *   it has no domain, so it has no vocabulary of its own (the `Skeleton` rule
 *   in `apps/web/CLAUDE.md`).
 */

import { render, screen, within } from '@testing-library/react';
import { Clock } from '@/lib/icons';
import { describe, expect, it } from 'vitest';

import { FormSection, FormSectionBands } from '../form-section';

describe('FormSection', () => {
  it('names the group so its fields are announced together', () => {
    render(
      <FormSection icon={Clock} title="Quand">
        {/* `aria-label` rather than a `<label>` pair: `jsx-a11y` cannot
            follow `htmlFor` → `id`, a limit `apps/web/CLAUDE.md` records, and
            the ratchet covers test files too. The oracle here is the GROUP,
            not how this stand-in field is named. */}
        <input aria-label="Heure" />
      </FormSection>
    );
    const group = screen.getByRole('group', { name: 'Quand' });
    expect(group).toContainElement(screen.getByLabelText('Heure'));
  });

  it('shows the title to sighted readers too', () => {
    render(
      <FormSection icon={Clock} title="Quand">
        <span />
      </FormSection>
    );
    expect(screen.getByText('Quand')).toBeVisible();
  });

  it('keeps the icon out of the accessible name', () => {
    const { container } = render(
      <FormSection icon={Clock} title="Quand">
        <span />
      </FormSection>
    );
    const svg = container.querySelector('svg');
    expect(svg).toHaveAttribute('aria-hidden', 'true');
    // The name is the title alone — no duplicated glyph label.
    expect(screen.getByRole('group', { name: 'Quand' })).toBeInTheDocument();
  });

  it('paints the icon in the theme colour, never grey', () => {
    // `apps/web/CLAUDE.md`: "A title always carries an icon, and a title icon
    // is never grey." The class is the oracle jsdom offers.
    const { container } = render(
      <FormSection icon={Clock} title="Quand">
        <span />
      </FormSection>
    );
    expect(container.querySelector('svg')!.getAttribute('class')).toContain('text-primary');
  });

  it('sets a nested group in a panel on the ground, its fields back on the card', () => {
    // Grounds alternate at every level (owner rule 2026-11-08): a card holds a
    // panel on the page's ground, whose fields return to the card's.
    render(
      <FormSection icon={Clock} title="Quand" surface="nested">
        <input aria-label="Heure" />
      </FormSection>
    );
    const group = screen.getByRole('group', { name: 'Quand' });
    const panel = group.parentElement!;
    expect(panel).toHaveClass('bg-background', 'border');
    expect(panel.className).toContain('[--lia-field-background:var(--color-card)]');
    // The legend stays the fieldset's own: the panel wraps it, never borders it.
    expect(group).not.toHaveClass('border');
    // The panel's title heads its fields, a step above their labels.
    expect(group.querySelector('legend')).toHaveClass('text-base', 'font-semibold', 'border-b');
  });

  it.each([undefined, 'grid gap-2'])(
    'lets its group shrink with its card, whatever spacing the caller asks (%s)',
    className => {
      // A fieldset is as wide as its widest unbreakable content unless told otherwise: one
      // long address inside it pushed the group's buttons past the card on a phone.
      render(
        <FormSection icon={Clock} title="Quand" className={className}>
          <span />
        </FormSection>
      );
      const group = screen.getByRole('group', { name: 'Quand' });
      expect(group).toHaveClass('min-w-0');
      expect(group).toHaveClass(...(className ?? 'space-y-4').split(' '));
    }
  );

  it('draws no panel when no surface is asked for', () => {
    render(
      <FormSection icon={Clock} title="Quand">
        <span />
      </FormSection>
    );
    expect(screen.getByRole('group', { name: 'Quand' }).parentElement).not.toHaveClass(
      'bg-background'
    );
  });
});

describe('FormSectionBands', () => {
  /** The legend naming a group: the element the band is drawn on. */
  const legendOf = (name: string) =>
    within(screen.getByRole('group', { name })).getByText(name).closest('legend');

  it('sets every title inside it on the band, a group a nested editor mounts included', () => {
    // The routine form holds groups it does not render itself (the generic
    // schedule editor, the webhook fields): the band must reach them without
    // their knowing who mounted them.
    function NestedEditor() {
      return (
        <div>
          <FormSection icon={Clock} title="Où">
            <span />
          </FormSection>
        </div>
      );
    }
    render(
      <FormSectionBands>
        <FormSection icon={Clock} title="Quand">
          <span />
        </FormSection>
        <NestedEditor />
      </FormSectionBands>
    );
    for (const name of ['Quand', 'Où']) {
      expect(legendOf(name)).toHaveClass('bg-primary/15', 'w-full', 'rounded-lg');
      // Still the GROUP's name, and the icon still repeats it in the theme colour.
      expect(legendOf(name)!.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
    }
  });

  it('leaves a form outside it as it was', () => {
    // The reminders mount the same schedule editor: they keep their plain titles.
    render(
      <FormSection icon={Clock} title="Quand">
        <span />
      </FormSection>
    );
    expect(legendOf('Quand')).not.toHaveClass('bg-primary/15');
  });
});
