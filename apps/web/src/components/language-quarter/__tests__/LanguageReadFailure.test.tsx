import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LanguageReadFailure, type QuarterRead } from '../LanguageReadFailure';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
afterEach(cleanup);

/** One read the page depends on, failing first, answering as the test decides on retry. */
function Page({ answer }: { answer: () => Promise<boolean> }) {
  const [error, setError] = useState<Error | null>(new Error('offline'));
  const read: QuarterRead = {
    error,
    refetch: async () => {
      setError(null);
      setError((await answer()) ? null : new Error('offline'));
    },
  };
  return (
    <>
      <h1 tabIndex={-1}>Quarter</h1>
      <input aria-label="Notes" />
      <LanguageReadFailure
        reads={[read]}
        lng="en"
        onRecovered={() => screen.getByRole('heading', { name: 'Quarter' }).focus()}
      />
    </>
  );
}

describe('a failed read', () => {
  it('keeps its button under the focus while reading again, then hands the focus to the page', async () => {
    let finish: (ok: boolean) => void = () => {};
    render(<Page answer={() => new Promise(done => (finish = done))} />);
    const retry = screen.getByRole('button', { name: 'languageQuarter.errors.retry' });
    retry.focus();

    fireEvent.click(retry);

    expect(retry).toHaveFocus();
    expect(retry).toHaveAttribute('aria-busy', 'true');
    await act(async () => finish(true));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByRole('heading', { name: 'Quarter' })).toHaveFocus();
  });

  it('never takes the keyboard from where the person moved it while the read ran', async () => {
    let finish: (ok: boolean) => void = () => {};
    render(<Page answer={() => new Promise(done => (finish = done))} />);
    const retry = screen.getByRole('button', { name: 'languageQuarter.errors.retry' });
    retry.focus();
    fireEvent.click(retry);

    // The person goes on typing elsewhere while the page is read again.
    const notes = screen.getByRole('textbox', { name: 'Notes' });
    act(() => notes.focus());
    await act(async () => finish(true));

    expect(screen.queryByRole('alert')).toBeNull();
    expect(notes).toHaveFocus();
  });

  it('stays said, its button still focused, when the read fails again', async () => {
    let finish: (ok: boolean) => void = () => {};
    render(<Page answer={() => new Promise(done => (finish = done))} />);
    const retry = screen.getByRole('button', { name: 'languageQuarter.errors.retry' });
    retry.focus();

    fireEvent.click(retry);
    await act(async () => finish(false));

    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'languageQuarter.errors.retry' })).toHaveFocus();
  });
});
