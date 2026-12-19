/**
 * The sub-section disclosure of the settings panel.
 *
 * The proactivity panel stacks a frequency form, eleven source switches and a
 * ten-row history. Shown at once that is a wall; the reader came to change one
 * thing. Each block therefore folds, and folds CLOSED — the panel is an index
 * you open, not a page you scroll past.
 *
 * Two properties beyond the visual: the platform owns the semantics (a real
 * `<details>`, so keyboard and announcement come for free), and a closed block
 * renders nothing — which is what keeps a collapsed history from fetching a
 * page nobody is looking at.
 */

import { describe, it, expect, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { Disclosure } from '../disclosure';
import { Bell } from '@/lib/icons';

describe('Disclosure', () => {
  it('is closed on arrival and shows nothing of its content', () => {
    renderWithProviders(
      <Disclosure icon={Bell} title="Historique">
        <p>contenu</p>
      </Disclosure>
    );

    expect(screen.getByText('Historique')).toBeInTheDocument();
    // Not merely hidden: absent. A `<details>` keeps its content in the DOM,
    // so a hook inside it would still run — and still fetch.
    expect(screen.queryByText('contenu')).not.toBeInTheDocument();
  });

  it('reveals its content when opened', async () => {
    const { user } = renderWithProviders(
      <Disclosure icon={Bell} title="Historique">
        <p>contenu</p>
      </Disclosure>
    );

    await user.click(screen.getByText('Historique'));

    expect(await screen.findByText('contenu')).toBeInTheDocument();
  });

  it('tells the caller when it opens, so a fetch can wait for it', async () => {
    const onOpenChange = vi.fn();
    const { user } = renderWithProviders(
      <Disclosure icon={Bell} title="Historique" onOpenChange={onOpenChange}>
        <p>contenu</p>
      </Disclosure>
    );

    await user.click(screen.getByText('Historique'));

    expect(onOpenChange).toHaveBeenCalledWith(true);
  });

  it('carries the platform disclosure semantics rather than a div with a handler', () => {
    const { container } = renderWithProviders(
      <Disclosure icon={Bell} title="Historique">
        <p>contenu</p>
      </Disclosure>
    );

    const details = container.querySelector('details');
    expect(details).toBeInTheDocument();
    expect(details?.querySelector('summary')).toHaveTextContent('Historique');
  });

  it('shows a badge next to the title when one is given', () => {
    renderWithProviders(
      <Disclosure icon={Bell} title="Historique" badge="57">
        <p>contenu</p>
      </Disclosure>
    );

    // Inside the summary: folded, the count is the only thing left to choose
    // from, exactly as the 360° sections do it.
    expect(screen.getByText('57')).toBeInTheDocument();
  });

  it('can be asked to start open', () => {
    renderWithProviders(
      <Disclosure icon={Bell} title="Historique" defaultOpen>
        <p>contenu</p>
      </Disclosure>
    );

    expect(screen.getByText('contenu')).toBeInTheDocument();
  });

  it('opens from an external action and reports the reader closing it', async () => {
    const onOpenChange = vi.fn();
    const content = (open: boolean) => (
      <Disclosure icon={Bell} title="Results" open={open} onOpenChange={onOpenChange}>
        <p>Matching records</p>
      </Disclosure>
    );
    const { user, rerender } = renderWithProviders(content(false));
    expect(screen.queryByText('Matching records')).not.toBeInTheDocument();
    rerender(content(true));
    expect(screen.getByText('Matching records')).toBeVisible();
    await user.click(screen.getByText('Results'));
    expect(onOpenChange).toHaveBeenLastCalledWith(false);
    rerender(content(false));
    expect(screen.queryByText('Matching records')).not.toBeInTheDocument();
  });

  it('stays open when its owner refuses the reader closing it', async () => {
    const onOpenChange = vi.fn();
    const { user } = renderWithProviders(
      <Disclosure icon={Bell} title="Proposals" open onOpenChange={onOpenChange}>
        <p>Work in progress</p>
      </Disclosure>
    );

    await user.click(screen.getByText('Proposals'));

    // The owner was asked, did not change its state: the content is still shown.
    expect(onOpenChange).toHaveBeenLastCalledWith(false);
    expect(screen.getByRole('group')).toHaveAttribute('open');
    expect(screen.getByText('Work in progress')).toBeVisible();
  });
});

describe('a parent re-render must not shut it under the reader', () => {
  // `open` is passed to a real `<details>`. Toggling a source switch above
  // makes the whole settings panel re-render, and a controlled `open` that
  // snapped back to `defaultOpen` would close the block the reader is using —
  // the same "unmounts under the user" defect class the peers panel had.
  it('stays open across a re-render of its parent', async () => {
    const { user, rerender } = renderWithProviders(
      <Disclosure icon={Bell} title="Historique">
        <p>contenu</p>
      </Disclosure>
    );

    await user.click(screen.getByText('Historique'));
    expect(await screen.findByText('contenu')).toBeInTheDocument();

    // Same props, new render pass — exactly what a settings mutation causes.
    rerender(
      <Disclosure icon={Bell} title="Historique">
        <p>contenu</p>
      </Disclosure>
    );

    expect(screen.getByText('contenu')).toBeInTheDocument();
  });

  it('stays open when a sibling prop changes', async () => {
    const { user, rerender } = renderWithProviders(
      <Disclosure icon={Bell} title="Historique" badge="1">
        <p>contenu</p>
      </Disclosure>
    );

    await user.click(screen.getByText('Historique'));
    expect(await screen.findByText('contenu')).toBeInTheDocument();

    // The badge is the refused-source count: it changes the moment the reader
    // flips a switch, which is precisely when the block must not close.
    rerender(
      <Disclosure icon={Bell} title="Historique" badge="2">
        <p>contenu</p>
      </Disclosure>
    );

    expect(screen.getByText('contenu')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();
  });
});

describe('richer header content (meta, icon classes)', () => {
  it('shows its meta while folded, inside the summary', () => {
    const { container } = renderWithProviders(
      <Disclosure icon={Bell} title="Appel" meta={<span>Terminé</span>}>
        <p>contenu</p>
      </Disclosure>
    );

    // An index entry: the states read without opening, the details do not.
    expect(container.querySelector('summary')).toHaveTextContent('Terminé');
    expect(screen.queryByText('contenu')).not.toBeInTheDocument();
  });

  it('shows a leading badge before its badge, each a pill of its own', () => {
    const { container } = renderWithProviders(
      <Disclosure
        icon={Bell}
        title="Rappels"
        badge="12"
        leadingBadge="3"
        leadingBadgeClassName="text-success"
      >
        <p>contenu</p>
      </Disclosure>
    );

    // Read while folded, like the badge it stands before.
    const lead = screen.getByText('3');
    const badge = screen.getByText('12');
    expect(container.querySelector('summary')).toContainElement(lead);
    expect(lead.compareDocumentPosition(badge) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // Side by side, never one pill nested in the other (two backgrounds).
    expect(lead).not.toContainElement(badge);
    expect(lead).toHaveClass('rounded-full', 'text-success');
  });

  it('shows a labelled figure and says its phrase, on the whole pill', () => {
    const { container } = renderWithProviders(
      <Disclosure
        icon={Bell}
        title="Rappels"
        badge="12"
        badgeLabel="12 au total"
        leadingBadge="3"
        leadingBadgeLabel="3 aujourd'hui"
      >
        <p>contenu</p>
      </Disclosure>
    );

    // Seen: the figures alone. Heard: each phrase, the bare figures silent.
    for (const [figure, phrase] of [
      ['3', "3 aujourd'hui"],
      ['12', '12 au total'],
    ]) {
      const shown = screen.getByText(figure);
      expect(shown).toHaveAttribute('aria-hidden', 'true');
      // The tooltip covers the pill, not only the glyphs: the drawn part fills it.
      expect(shown).toHaveAttribute('title', phrase);
      expect(shown).toHaveClass('block');
      expect(screen.getByText(phrase)).toHaveClass('sr-only');
      expect(shown.parentElement).toContainElement(screen.getByText(phrase));
    }
    expect(container.querySelector('summary')).toHaveTextContent("3 aujourd'hui");
  });

  it('keeps an unlabelled badge a single pill, as every other caller draws it', () => {
    renderWithProviders(
      <Disclosure icon={Bell} title="Historique" badge="57">
        <p>contenu</p>
      </Disclosure>
    );

    const pill = screen.getByText('57');
    expect(pill).toHaveClass('rounded-full', 'px-2');
    expect(pill).not.toHaveAttribute('aria-hidden');
  });

  it('renders exactly as before when no meta is given', () => {
    const { container } = renderWithProviders(
      <Disclosure icon={Bell} title="Historique" description="Dix dernières">
        <p>contenu</p>
      </Disclosure>
    );

    const summary = container.querySelector('summary');
    expect(summary).toHaveTextContent('HistoriqueDix dernières');
  });

  it('adds caller classes to the title icon without losing the theme colour', () => {
    const { container } = renderWithProviders(
      <Disclosure icon={Bell} title="Appel" iconClassName="animate-spin">
        <p>contenu</p>
      </Disclosure>
    );

    const icon = container.querySelector('summary svg');
    expect(icon).toHaveClass('animate-spin');
    expect(icon).toHaveClass('text-primary');
  });
});

describe('the chevron says THIS block is open, not an ancestor', () => {
  it('keeps a folded block nested in an open one pointing down', async () => {
    // `group-open:` matched any open ancestor `group`: a folded « why » panel
    // inside the open « recent discussions » one showed an open chevron.
    const { user } = renderWithProviders(
      <Disclosure icon={Bell} title="Parent">
        <Disclosure icon={Bell} title="Enfant">
          <p>contenu</p>
        </Disclosure>
      </Disclosure>
    );
    const chevronOf = (title: string) =>
      screen.getByText(title).closest('summary')?.querySelector('svg:last-child');

    expect(chevronOf('Parent')).not.toHaveClass('rotate-180');
    await user.click(screen.getByText('Parent'));
    expect(chevronOf('Parent')).toHaveClass('rotate-180');
    expect(chevronOf('Enfant')).not.toHaveClass('rotate-180');

    await user.click(screen.getByText('Enfant'));
    expect(chevronOf('Enfant')).toHaveClass('rotate-180');
  });
});
