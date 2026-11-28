/**
 * usePressedButton — of several buttons sharing one act in flight, only the pressed one says it
 * is busy; the others refuse meanwhile and stay focusable (owner rule 2026-11-26).
 */
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { act, renderHook, renderWithProviders, screen } from '@/__tests__/test-utils';
import { Button } from '@/components/ui/button';

import { usePressedButton } from '../usePressedButton';

function Pager({ busy, atEnd, go }: { busy: boolean; atEnd: boolean; go: (to: string) => void }) {
  const page = usePressedButton<'previous' | 'next'>(busy);
  return (
    <>
      <Button {...page('previous', () => go('previous'))}>Previous</Button>
      <Button {...page('next', () => go('next'), atEnd)}>Next</Button>
    </>
  );
}

function Harness({ go }: { go: (to: string) => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <>
      <Pager
        busy={busy}
        atEnd={false}
        go={to => {
          go(to);
          setBusy(true);
        }}
      />
      <button type="button" onClick={() => setBusy(false)}>
        Done
      </button>
      <button type="button" onClick={() => setBusy(true)}>
        Elsewhere
      </button>
    </>
  );
}

/** A button that cannot act now (a pager at its end): its press starts nothing. */
function Refused() {
  const [busy, setBusy] = useState(false);
  const page = usePressedButton<'next'>(busy);
  return (
    <>
      <Button {...page('next', () => undefined, !busy)}>Next</Button>
      <button type="button" onClick={() => setBusy(true)}>
        Elsewhere
      </button>
    </>
  );
}

/** A press whose act asks first: the person dismisses it, and another act starts elsewhere. */
function Dismissed() {
  const [busy, setBusy] = useState(false);
  const page = usePressedButton<'remove'>(busy);
  return (
    <>
      <Button {...page('remove', async () => Promise.resolve(false))}>Remove</Button>
      <button type="button" onClick={() => setBusy(true)}>
        Elsewhere
      </button>
    </>
  );
}

/** A press that only opens a dialog: it says it started nothing. */
function OpensOnly() {
  const [busy, setBusy] = useState(false);
  const page = usePressedButton<'edit'>(busy);
  return (
    <>
      <Button {...page('edit', () => false)}>Edit</Button>
      <button type="button" onClick={() => setBusy(true)}>
        Elsewhere
      </button>
    </>
  );
}

/** An act whose answer was lost: the group still refuses, nothing is on its way. */
function Lost() {
  const [status, setStatus] = useState<'idle' | 'busy' | 'uncertain'>('idle');
  const page = usePressedButton<'next'>(status !== 'idle', status === 'busy');
  return (
    <>
      <Button {...page('next', () => setStatus('busy'))}>Next</Button>
      <button type="button" onClick={() => setStatus('uncertain')}>
        Lost
      </button>
    </>
  );
}

describe('usePressedButton', () => {
  it('says busy on the pressed button alone, and refuses every press meanwhile', async () => {
    const go = vi.fn();
    const { user } = renderWithProviders(<Harness go={go} />);
    const next = screen.getByRole('button', { name: 'Next' });
    const previous = screen.getByRole('button', { name: 'Previous' });

    await user.click(next);

    expect(go).toHaveBeenCalledExactlyOnceWith('next');
    expect(next).toHaveAttribute('aria-busy', 'true');
    expect(previous).not.toHaveAttribute('aria-busy');
    for (const button of [next, previous]) {
      expect(button).not.toBeDisabled();
      expect(button).toHaveAttribute('aria-disabled', 'true');
    }
    expect(next).toHaveFocus();
    await user.click(previous);
    expect(go).toHaveBeenCalledOnce();
  });

  it('forgets the press once its act is over: an act started elsewhere spins none', async () => {
    const go = vi.fn();
    const { user } = renderWithProviders(<Harness go={go} />);
    const next = screen.getByRole('button', { name: 'Next' });
    const previous = screen.getByRole('button', { name: 'Previous' });

    await user.click(next);
    await user.click(screen.getByRole('button', { name: 'Done' }));
    await user.click(screen.getByRole('button', { name: 'Elsewhere' }));

    for (const button of [next, previous]) {
      expect(button).not.toHaveAttribute('aria-busy');
      expect(button).toHaveAttribute('aria-disabled', 'true');
    }
  });

  it('forgets a press whose confirmation was dismissed: a later act spins none', async () => {
    const { user } = renderWithProviders(<Dismissed />);
    const remove = screen.getByRole('button', { name: 'Remove' });

    // The act asks first, and the person says no: its promise settles, nothing was started.
    await user.click(remove);
    await user.click(screen.getByRole('button', { name: 'Elsewhere' }));

    expect(remove).not.toHaveAttribute('aria-busy');
    expect(remove).toHaveAttribute('aria-disabled', 'true');
  });

  it('forgets a press that only opened a dialog', async () => {
    const { user } = renderWithProviders(<OpensOnly />);
    const edit = screen.getByRole('button', { name: 'Edit' });

    await user.click(edit);
    await user.click(screen.getByRole('button', { name: 'Elsewhere' }));

    expect(edit).not.toHaveAttribute('aria-busy');
  });

  it('forgets a press whose act throws: its error goes on, its press does not', () => {
    const { result, rerender } = renderHook(({ busy }) => usePressedButton<'save'>(busy), {
      initialProps: { busy: false },
    });
    const failing = () => {
      throw new Error('refused');
    };

    expect(() => act(() => result.current('save', failing).onClick())).toThrow('refused');
    // An act started elsewhere afterwards spins nothing.
    rerender({ busy: true });

    expect(result.current('save', failing).isLoading).toBe(false);
  });

  it('remembers no press it refused: a later act spins none', async () => {
    const { user } = renderWithProviders(<Refused />);
    const next = screen.getByRole('button', { name: 'Next' });

    await user.click(next);
    await user.click(screen.getByRole('button', { name: 'Elsewhere' }));

    expect(next).not.toHaveAttribute('aria-busy');
    expect(next).toHaveAttribute('aria-disabled', 'true');
  });

  it('spins nothing while an act whose answer was lost holds the group', async () => {
    const { user } = renderWithProviders(<Lost />);
    const next = screen.getByRole('button', { name: 'Next' });

    await user.click(next);
    expect(next).toHaveAttribute('aria-busy', 'true');
    await user.click(screen.getByRole('button', { name: 'Lost' }));

    expect(next).not.toHaveAttribute('aria-busy');
    expect(next).toHaveAttribute('aria-disabled', 'true');
  });

  it('refuses a button that cannot act now, focusable', async () => {
    const go = vi.fn();
    const { user } = renderWithProviders(<Pager busy={false} atEnd go={go} />);
    const next = screen.getByRole('button', { name: 'Next' });

    await user.click(next);

    expect(go).not.toHaveBeenCalled();
    expect(next).toHaveAttribute('aria-disabled', 'true');
    expect(next).not.toBeDisabled();
    expect(next).toHaveFocus();
  });
});
