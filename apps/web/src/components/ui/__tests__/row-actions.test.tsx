/**
 * RowActions — the unified row-action pattern (layout program, 2026-08-05).
 *
 * The contract under guard: every action is reachable WITHOUT a hover (the
 * pattern this component replaced tabbed keyboard users onto invisible
 * `opacity-0` buttons), the destructive action carries its red at rest, and
 * the phone path is a menu whose trigger names the row.
 */

import { describe, it, expect, vi } from 'vitest';
import userEvent from '@testing-library/user-event';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { Pencil, Trash2, Unlink } from '@/lib/icons';
import { IconStyleContext } from '@/lib/icon-style-context';
import { colorHue, parseArtwork, reachableColors } from '@/lib/icons/__tests__/catalogue-paints';
import { RowActions } from '../row-actions';

function makeActions(overrides?: { onEdit?: () => void; onDelete?: () => void }) {
  return [
    {
      key: 'edit',
      label: 'Edit Standup',
      icon: Pencil,
      onSelect: overrides?.onEdit ?? vi.fn(),
    },
    {
      key: 'delete',
      label: 'Delete Standup',
      icon: Trash2,
      tone: 'destructive' as const,
      onSelect: overrides?.onDelete ?? vi.fn(),
    },
  ];
}

describe('RowActions', () => {
  it('renders one always-visible icon button per action, never hover-gated', () => {
    renderWithProviders(<RowActions actions={makeActions()} menuLabel="Actions — Standup" />);
    const edit = screen.getByRole('button', { name: 'Edit Standup' });
    const del = screen.getByRole('button', { name: 'Delete Standup' });
    expect(edit.className).not.toContain('opacity-0');
    expect(del.className).not.toContain('opacity-0');
  });

  it('carries the destructive red at rest, not on hover only', () => {
    renderWithProviders(<RowActions actions={makeActions()} menuLabel="Actions — Standup" />);
    expect(screen.getByRole('button', { name: 'Delete Standup' }).className).toContain(
      'text-destructive'
    );
    expect(screen.getByRole('button', { name: 'Edit Standup' }).className).not.toContain(
      'text-destructive'
    );
  });

  it.each([
    ['Trash2', Trash2],
    ['Unlink', Unlink],
  ] as const)('keeps %s destructive artwork red in Flex on both action paths', async (_, icon) => {
    const onDelete = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(
      <IconStyleContext.Provider value="flex">
        <RowActions
          actions={[{ ...makeActions({ onDelete })[1], icon }]}
          menuLabel="Actions — Standup"
        />
      </IconStyleContext.Provider>
    );
    const expectRedArtwork = (control: HTMLElement) => {
      const svg = control.querySelector('svg');
      expect(svg).toHaveAttribute('data-icon-style', 'flex');
      const paints = reachableColors(parseArtwork(svg?.innerHTML ?? ''));
      expect(
        paints.some(paint => {
          const hue = colorHue(paint);
          return hue !== null && (hue >= 330 || hue <= 15);
        })
      ).toBe(true);
    };

    const button = screen.getByRole('button', { name: 'Delete Standup' });
    expectRedArtwork(button);
    await user.click(button);
    expect(onDelete).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Actions — Standup' }));
    const item = await screen.findByRole('menuitem', { name: 'Delete Standup' });
    expectRedArtwork(item);
    await user.click(item);
    expect(onDelete).toHaveBeenCalledTimes(2);
  });

  it('fires onSelect from the icon button', async () => {
    const onEdit = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<RowActions actions={makeActions({ onEdit })} menuLabel="A" />);
    await user.click(screen.getByRole('button', { name: 'Edit Standup' }));
    expect(onEdit).toHaveBeenCalledTimes(1);
  });

  it('exposes the phone path as a named menu listing every action', async () => {
    const onDelete = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(
      <RowActions actions={makeActions({ onDelete })} menuLabel="Actions — Standup" />
    );

    await user.click(screen.getByRole('button', { name: 'Actions — Standup' }));
    const deleteItem = await screen.findByRole('menuitem', { name: 'Delete Standup' });
    expect(screen.getByRole('menuitem', { name: 'Edit Standup' })).toBeInTheDocument();
    expect(deleteItem.className).toContain('text-destructive');

    await user.click(deleteItem);
    expect(onDelete).toHaveBeenCalledTimes(1);
  });

  it('says an act in its own word in the menu, the icon keeping the row’s name', async () => {
    const user = userEvent.setup();
    const [edit, remove] = makeActions();
    renderWithProviders(
      <RowActions actions={[{ ...edit, menuText: 'Edit' }, remove]} menuLabel="Actions — Standup" />
    );

    expect(screen.getByRole('button', { name: 'Edit Standup', hidden: true })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Actions — Standup' }));

    expect(await screen.findByRole('menuitem', { name: 'Edit' })).toBeInTheDocument();
    expect(screen.queryByRole('menuitem', { name: 'Edit Standup' })).toBeNull();
    expect(screen.getByRole('menuitem', { name: 'Delete Standup' })).toBeInTheDocument();
  });

  it('keeps a loading action focusable but guards activation', async () => {
    const actions = [
      { key: 'edit', label: 'Edit', icon: Pencil, onSelect: vi.fn(), disabled: true },
      { key: 'delete', label: 'Delete', icon: Trash2, onSelect: vi.fn(), loading: true },
    ];
    const { user } = renderWithProviders(<RowActions actions={actions} menuLabel="A" />);
    expect(screen.getByRole('button', { name: 'Edit' })).toBeDisabled();
    const pending = screen.getByRole('button', { name: 'Delete' });
    expect(pending).toHaveAttribute('aria-disabled', 'true');
    pending.focus();
    await user.keyboard('{Enter}');
    await user.click(pending);
    expect(pending).toHaveFocus();
    expect(actions[1].onSelect).not.toHaveBeenCalled();
  });
});

describe('RowActions — link actions (ADR-259)', () => {
  it('renders an href action as a real link on both paths, named like the others', async () => {
    renderWithProviders(
      <RowActions
        actions={[
          {
            key: 'download',
            label: 'Download Standup',
            icon: Pencil,
            href: 'https://api.test/documents/d1/download',
            onSelect: vi.fn(),
          },
        ]}
        menuLabel="Actions — Standup"
      />
    );
    const link = screen.getByRole('link', { name: 'Download Standup' });
    expect(link).toHaveAttribute('href', 'https://api.test/documents/d1/download');
    expect(link).toHaveAttribute('download');

    await userEvent.click(screen.getByRole('button', { name: 'Actions — Standup' }));
    const item = await screen.findByRole('menuitem', { name: 'Download Standup' });
    expect(item.tagName).toBe('A');
    expect(item).toHaveAttribute('href', 'https://api.test/documents/d1/download');
  });
});

describe('RowActions — pinned actions (owner request 2026-11-27)', () => {
  it('draws a pinned action once, beside the ⋮, and never in its menu', async () => {
    const onDelete = vi.fn();
    const user = userEvent.setup();
    const [edit, remove] = makeActions({ onDelete });
    renderWithProviders(
      <RowActions actions={[edit, { ...remove, pinned: true }]} menuLabel="Actions — Standup" />
    );

    // One node at every width: the expanded icons and the folded path share it.
    const pinned = screen.getAllByRole('button', { name: 'Delete Standup', hidden: true });
    expect(pinned).toHaveLength(1);
    expect(pinned[0]).toHaveClass('text-destructive');
    expect(pinned[0].closest('.sm\\:flex')).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Actions — Standup' }));
    expect(await screen.findByRole('menuitem', { name: 'Edit Standup' })).toBeInTheDocument();
    expect(screen.queryByRole('menuitem', { name: 'Delete Standup' })).toBeNull();
    await user.keyboard('{Escape}');

    await user.click(pinned[0]);
    expect(onDelete).toHaveBeenCalledTimes(1);
  });

  it('gives a pinned action the folded trigger’s square in a compact row', () => {
    const [edit, remove] = makeActions();
    renderWithProviders(
      <RowActions
        actions={[edit, { ...remove, pinned: true }]}
        menuLabel="Actions — Standup"
        compact
      />
    );

    expect(screen.getByRole('button', { name: 'Delete Standup' })).toHaveClass('h-7', 'w-7');
    expect(screen.getByRole('button', { name: 'Actions — Standup' })).toHaveClass('h-7', 'w-7');
  });

  it('says on the ⋮ that one of its acts is on its way, still openable', async () => {
    const user = userEvent.setup();
    const [edit, remove] = makeActions();
    const { rerender } = renderWithProviders(
      <RowActions actions={[edit, remove]} menuLabel="Actions — Standup" />
    );
    const trigger = screen.getByRole('button', { name: 'Actions — Standup' });
    expect(trigger).not.toHaveAttribute('aria-busy');

    rerender(
      <RowActions actions={[edit, { ...remove, loading: true }]} menuLabel="Actions — Standup" />
    );

    expect(trigger).toHaveAttribute('aria-busy', 'true');
    expect(trigger).not.toBeDisabled();
    await user.click(trigger);
    expect(await screen.findByRole('menuitem', { name: 'Delete Standup' })).toHaveAttribute(
      'aria-disabled',
      'true'
    );
  });

  it('draws no ⋮ when every action is pinned', () => {
    const [, remove] = makeActions();
    renderWithProviders(
      <RowActions actions={[{ ...remove, pinned: true }]} menuLabel="Actions — Standup" />
    );

    expect(screen.getByRole('button', { name: 'Delete Standup' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Actions — Standup' })).toBeNull();
  });
});

describe('RowActions — page actions', () => {
  it('renders a `to` action as a link to the page on both paths, never a download', async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <RowActions
        actions={[
          {
            key: 'open',
            label: 'Open the e-mail from Claire',
            menuText: 'Open the e-mail',
            icon: Pencil,
            to: '/en/dashboard/tools/mail?id=m1',
            onSelect: vi.fn(),
          },
        ]}
        menuLabel="Actions — Claire"
      />
    );

    const link = screen.getByRole('link', { name: 'Open the e-mail from Claire' });
    expect(link).toHaveAttribute('href', '/en/dashboard/tools/mail?id=m1');
    expect(link).not.toHaveAttribute('download');

    await user.click(screen.getByRole('button', { name: 'Actions — Claire' }));
    const item = await screen.findByRole('menuitem', { name: 'Open the e-mail' });
    expect(item.tagName).toBe('A');
    expect(item).toHaveAttribute('href', '/en/dashboard/tools/mail?id=m1');
    expect(item).not.toHaveAttribute('download');
  });
});

describe('RowActions — blocked actions', () => {
  it('states a blocked action with aria-disabled, keeps it focusable and still fires it', async () => {
    const onSelect = vi.fn();
    renderWithProviders(
      <RowActions
        actions={[{ key: 'add', label: 'Add Standup', icon: Pencil, onSelect, blocked: true }]}
        menuLabel="Actions — Standup"
      />
    );
    const button = screen.getByRole('button', { name: 'Add Standup' });
    expect(button).toHaveAttribute('aria-disabled', 'true');
    expect(button).not.toBeDisabled();
    button.focus();
    expect(button).toHaveFocus();
    await userEvent.click(button);
    expect(onSelect).toHaveBeenCalledTimes(1);
  });
});

describe('RowActions — a phone alone (owner request 2026-12-05)', () => {
  it('draws the named ⋮ alone, no icon that no width shows, and hides from sm', async () => {
    const onDelete = vi.fn();
    const user = userEvent.setup();
    const { container } = renderWithProviders(
      <RowActions phoneOnly actions={makeActions({ onDelete })} menuLabel="Actions — Standup" />
    );
    expect(screen.queryByRole('button', { name: 'Edit Standup' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Delete Standup' })).toBeNull();
    expect(container.firstElementChild?.className).toMatch(/(^|\s)sm:hidden(\s|$)/);

    await user.click(screen.getByRole('button', { name: 'Actions — Standup' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Delete Standup' }));
    expect(onDelete).toHaveBeenCalledTimes(1);
  });
});
