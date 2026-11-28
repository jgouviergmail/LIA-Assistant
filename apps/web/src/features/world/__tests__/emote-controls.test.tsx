import { fireEvent, render, screen } from '@testing-library/react';
import { createRef, useState, type ComponentProps } from 'react';
import { expect, it, vi } from 'vitest';
import { WorldEmoteControls } from '../WorldEmoteControls';
import userEvent from '@testing-library/user-event';

function TestEmoteControls(
  props: Omit<ComponentProps<typeof WorldEmoteControls>, 'open' | 'onOpenChange'>
) {
  const [open, setOpen] = useState(false);
  return <WorldEmoteControls {...props} open={open} onOpenChange={setOpen} />;
}

it('dispatches shortcuts only from the focused scene and ignores typing, repeats and disabled input', () => {
  const canvas = createRef<HTMLCanvasElement>();
  const send = vi.fn();
  const { rerender, unmount } = render(
    <>
      <canvas ref={canvas} tabIndex={0} aria-label="World scene" />
      <input aria-label="chat" />
      <TestEmoteControls
        lng="fr"
        canvasRef={canvas}
        disabled={false}
        onSelect={send}
        onReturnFocus={() => {}}
      />
    </>
  );
  fireEvent.keyDown(screen.getByRole('textbox'), { code: 'Digit1' });
  expect(send).not.toHaveBeenCalled();
  canvas.current?.focus();
  fireEvent.keyDown(canvas.current!, { code: 'Digit1', repeat: true });
  fireEvent.keyDown(canvas.current!, { code: 'Digit1', ctrlKey: true });
  expect(send).not.toHaveBeenCalled();
  fireEvent.keyDown(canvas.current!, { code: 'Digit1' });
  expect(send).toHaveBeenCalledExactlyOnceWith('wave');
  rerender(
    <>
      <canvas ref={canvas} tabIndex={0} aria-label="World scene" />
      <TestEmoteControls
        lng="fr"
        canvasRef={canvas}
        disabled
        onSelect={send}
        onReturnFocus={() => {}}
      />
    </>
  );
  canvas.current?.focus();
  fireEvent.keyDown(canvas.current!, { code: 'Digit2' });
  expect(send).toHaveBeenCalledTimes(1);
  unmount();
  fireEvent.keyDown(document, { code: 'Digit2' });
  expect(send).toHaveBeenCalledTimes(1);
});

it('offers all six native menu actions, returns focus after selection and keeps Escape on the trigger', async () => {
  const user = userEvent.setup();
  const canvas = createRef<HTMLCanvasElement>();
  const select = vi.fn();
  const focus = vi.fn(() => canvas.current?.focus());
  render(
    <>
      <canvas ref={canvas} tabIndex={0} aria-label="World scene" />
      <TestEmoteControls
        lng="fr"
        canvasRef={canvas}
        disabled={false}
        onSelect={select}
        onReturnFocus={focus}
      />
    </>
  );
  const trigger = screen.getByRole('button');
  await user.click(trigger);
  expect(screen.getAllByRole('menuitem')).toHaveLength(6);
  await user.click(screen.getAllByRole('menuitem')[0]);
  expect(select).toHaveBeenCalledExactlyOnceWith('wave');
  expect(focus).toHaveBeenCalledOnce();
  expect(canvas.current).toHaveFocus();
  expect(screen.getByRole('menu')).toBeVisible();
  await user.keyboard('{Escape}');
  expect(trigger).toHaveFocus();
  expect(focus).toHaveBeenCalledOnce();
});

it('preserves an open menu through a pause and refuses to open it while paused', async () => {
  const user = userEvent.setup();
  const canvas = createRef<HTMLCanvasElement>();
  const select = vi.fn();
  const controls = (disabled: boolean) => (
    <>
      <canvas ref={canvas} tabIndex={0} aria-label="World scene" />
      <TestEmoteControls
        lng="fr"
        canvasRef={canvas}
        disabled={disabled}
        onSelect={select}
        onReturnFocus={() => canvas.current?.focus()}
      />
    </>
  );
  const { rerender } = render(controls(false));
  const trigger = screen.getByRole('button', { name: 'world.emotes.title' });
  await user.click(trigger);
  expect(screen.getAllByRole('menuitem')).toHaveLength(6);
  rerender(controls(true));
  expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  rerender(controls(false));
  expect(screen.getByRole('menu')).toBeVisible();
  await user.click(trigger);
  expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  trigger.focus();
  rerender(controls(true));
  expect(trigger).toHaveFocus();
  expect(trigger).not.toBeDisabled();
  expect(trigger).toHaveAttribute('aria-disabled', 'true');
  await user.click(trigger);
  await user.keyboard('{Enter}');
  expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  expect(select).not.toHaveBeenCalled();
  rerender(controls(false));
  await user.click(trigger);
  expect(screen.getAllByRole('menuitem')).toHaveLength(6);
});
