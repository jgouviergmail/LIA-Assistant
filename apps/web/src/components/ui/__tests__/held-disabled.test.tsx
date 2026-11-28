/**
 * A control disabled while it holds the keyboard keeps it, refusing in its own way, until the
 * person moves it on (owner rule 2026-11-26: the focus is never lost; ADR-206 amendment). The
 * `disabled` attribute would blur it and throw the keyboard to `<body>`; once the focus leaves,
 * the control is plainly disabled, out of the tab order.
 */
import { describe, expect, it, vi } from 'vitest';

import { act, fireEvent, renderWithProviders, screen } from '@/__tests__/test-utils';

import { Button } from '../button';
import { Checkbox } from '../checkbox';
import { FilterChip } from '../filter-chip';
import { Input } from '../input';
import { NativeSelect } from '../native-select';
import { Switch } from '../switch';
import { Textarea } from '../textarea';

/** One control of each primitive, all disabled at once, and a way out. */
function Controls({ off, onAct }: { off: boolean; onAct: () => void }) {
  return (
    <>
      {/* A field acts on its keys (an Enter that sends): held, it hears none of them. */}
      <Input aria-label="Name" disabled={off} defaultValue="Ana" onKeyDown={onAct} />
      <Textarea aria-label="Words" disabled={off} defaultValue="Hello" onKeyDown={onAct} />
      <Checkbox aria-label="Keep" disabled={off} onChange={onAct} />
      <Switch aria-label="On" disabled={off} onCheckedChange={onAct} />
      <FilterChip label="Unread" disabled={off} onToggle={onAct} />
      <NativeSelect aria-label="Order" disabled={off} value="a" onChange={onAct}>
        <option value="a">A</option>
        <option value="b">B</option>
      </NativeSelect>
      <button type="button">Out</button>
    </>
  );
}

const CONTROLS = [
  () => screen.getByRole('textbox', { name: 'Name' }),
  () => screen.getByRole('textbox', { name: 'Words' }),
  () => screen.getByRole('checkbox', { name: 'Keep' }),
  () => screen.getByRole('switch', { name: 'On' }),
  () => screen.getByRole('button', { name: 'Unread' }),
  () => screen.getByRole('combobox', { name: 'Order' }),
];

describe('a control disabled under the keyboard', () => {
  it.each(CONTROLS.map((find, index) => [index, find] as const))(
    'keeps it, refusing, until the focus moves on (#%i)',
    async (_index, find) => {
      const onAct = vi.fn();
      const { rerender, user } = renderWithProviders(<Controls off={false} onAct={onAct} />);
      const control = find();
      control.focus();

      rerender(<Controls off onAct={onAct} />);

      expect(control).toHaveFocus();
      expect(control).not.toBeDisabled();
      expect(control).toHaveAttribute('aria-disabled', 'true');
      await user.keyboard(' ');
      await user.click(control);
      expect(onAct).not.toHaveBeenCalled();

      await user.click(screen.getByRole('button', { name: 'Out' }));
      expect(control).toBeDisabled();
    }
  );

  it('keeps a held field read-only: its words stay as they were', async () => {
    const { rerender, user } = renderWithProviders(<Controls off={false} onAct={vi.fn()} />);
    const name = screen.getByRole('textbox', { name: 'Name' });
    name.focus();
    rerender(<Controls off onAct={vi.fn()} />);

    expect(name).toHaveAttribute('readonly');
    await user.type(name, ' Lima');
    expect(name).toHaveValue('Ana');
  });

  it('leaves every control plainly disabled when none holds the keyboard', () => {
    renderWithProviders(<Controls off onAct={vi.fn()} />);
    for (const find of CONTROLS) {
      expect(find()).toBeDisabled();
    }
  });

  it('stays held while the window is away: the page keeps it as its focused control', () => {
    const { rerender } = renderWithProviders(<Controls off={false} onAct={vi.fn()} />);
    const unread = screen.getByRole('button', { name: 'Unread' });
    unread.focus();
    rerender(<Controls off onAct={vi.fn()} />);

    // Another application takes the focus: the control blurs, and stays the page's active one.
    fireEvent.blur(unread, { relatedTarget: null });
    rerender(<Controls off onAct={vi.fn()} />);

    expect(unread).not.toBeDisabled();
    expect(unread).toHaveAttribute('aria-disabled', 'true');
  });

  it('keeps a held list on its value: a choice is refused', async () => {
    const onAct = vi.fn();
    const { rerender, user } = renderWithProviders(<Controls off={false} onAct={onAct} />);
    const order = screen.getByRole('combobox', { name: 'Order' });
    order.focus();
    rerender(<Controls off onAct={onAct} />);

    await user.selectOptions(order, 'b');

    expect(onAct).not.toHaveBeenCalled();
    expect(order).toHaveValue('a');
  });

  it('disables a field read-only cannot hold, as before', () => {
    function File({ off }: { off: boolean }) {
      return <Input aria-label="File" type="file" disabled={off} />;
    }
    const { rerender, container } = renderWithProviders(<File off={false} />);
    const file = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    file.focus();
    rerender(<File off />);
    // A file picker would still open under `readonly`: it is disabled outright.
    expect(file).toBeDisabled();
  });

  it('runs none of a held button’s own press handlers, as `disabled` would have it', async () => {
    // A press-and-hold button (the composer's microphone): held, a press starts nothing.
    const pressed = vi.fn();
    function Talk({ off }: { off: boolean }) {
      return (
        <Button
          disabled={off}
          onMouseDown={pressed}
          onTouchStart={pressed}
          onPointerUp={pressed}
          onKeyDown={pressed}
          onKeyUp={pressed}
        >
          Talk
        </Button>
      );
    }
    const { rerender, user } = renderWithProviders(<Talk off={false} />);
    const talk = screen.getByRole('button', { name: 'Talk' });
    talk.focus();
    rerender(<Talk off />);

    await user.pointer({ keys: '[MouseLeft]', target: talk });
    fireEvent.touchStart(talk);
    await user.keyboard(' {Enter}');

    expect(pressed).not.toHaveBeenCalled();
    expect(talk).toHaveFocus();
  });

  it('still tells the caller its focus and its blur while held', async () => {
    const onFocus = vi.fn();
    const onBlur = vi.fn();
    function Talk({ off }: { off: boolean }) {
      return (
        <>
          <Button disabled={off} onFocus={onFocus} onBlur={onBlur}>
            Talk
          </Button>
          <button type="button">Out</button>
        </>
      );
    }
    const { rerender, user } = renderWithProviders(<Talk off={false} />);
    const talk = screen.getByRole('button', { name: 'Talk' });
    act(() => talk.focus());
    rerender(<Talk off />);
    expect(onFocus).toHaveBeenCalledOnce();

    await user.click(screen.getByRole('button', { name: 'Out' }));

    expect(onBlur).toHaveBeenCalledOnce();
    expect(talk).toBeDisabled();
  });

  it('hears its handlers again once it is no longer held', async () => {
    const pressed = vi.fn();
    function Talk({ off }: { off: boolean }) {
      return (
        <Button disabled={off} onMouseDown={pressed}>
          Talk
        </Button>
      );
    }
    const { rerender, user } = renderWithProviders(<Talk off={false} />);
    const talk = screen.getByRole('button', { name: 'Talk' });
    talk.focus();
    rerender(<Talk off />);
    rerender(<Talk off={false} />);

    await user.pointer({ keys: '[MouseLeft]', target: talk });

    expect(pressed).toHaveBeenCalledOnce();
  });

  it('opens no menu from a refusing chip, by pointer or by key', async () => {
    const opened = vi.fn();
    const { user } = renderWithProviders(
      <FilterChip
        label="Sort"
        busy
        aria-haspopup="menu"
        onPointerDown={opened}
        onKeyDown={event => {
          if (event.key === 'Enter' || event.key === ' ' || event.key === 'ArrowDown') opened();
        }}
      />
    );
    const chip = screen.getByRole('button', { name: 'Sort' });

    await user.click(chip);
    chip.focus();
    await user.keyboard('{Enter}{ArrowDown} ');

    expect(opened).not.toHaveBeenCalled();
  });
});
