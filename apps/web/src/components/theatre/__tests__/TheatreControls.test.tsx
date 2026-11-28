import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { TheatreControls } from '../TheatreControls';
import { TrainingWords } from '../TrainingWords';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
afterEach(cleanup);

describe('the lifecycle controls', () => {
  it('speak of a rehearsal in the Theatre', () => {
    render(
      <TheatreControls
        phase="practising"
        busy={false}
        canStart
        nativeHeld={false}
        lng="en"
        onAction={vi.fn()}
      />
    );

    expect(screen.getByRole('button', { name: 'theatre.pause' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'theatre.stop' })).toBeInTheDocument();
  });

  it('speak of a conversation in the language quarter, and act the same', () => {
    const onAction = vi.fn();
    render(
      <TrainingWords words={{ 'theatre.start': 'languageQuarter.controls.start' }}>
        <TheatreControls
          phase="preparing"
          busy={false}
          canStart
          nativeHeld={false}
          lng="en"
          onAction={onAction}
        />
      </TrainingWords>
    );

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.controls.start' }));

    expect(onAction).toHaveBeenCalledWith('start');
  });

  it('hold a start and an edit while a paid run is under way, which either would lose', () => {
    const onAction = vi.fn();
    const onEdit = vi.fn();
    render(
      <TheatreControls
        phase="preparing"
        busy={false}
        runBusy
        canStart
        nativeHeld={false}
        lng="en"
        onAction={onAction}
        onEdit={onEdit}
      />
    );

    for (const name of ['theatre.start', 'theatre.edit']) {
      const control = screen.getByRole('button', { name });
      // Busy, never disabled: the control keeps its place in the tab order.
      expect(control).toHaveAttribute('aria-busy', 'true');
      expect(control).not.toBeDisabled();
      fireEvent.click(control);
    }

    expect(onAction).not.toHaveBeenCalled();
    expect(onEdit).not.toHaveBeenCalled();
  });

  it('leave a pause and a stop free while a run is under way', () => {
    const onAction = vi.fn();
    render(
      <TheatreControls
        phase="practising"
        busy={false}
        runBusy
        canStart
        nativeHeld={false}
        lng="en"
        onAction={onAction}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: 'theatre.pause' }));
    fireEvent.click(screen.getByRole('button', { name: 'theatre.stop' }));

    expect(onAction.mock.calls).toEqual([['pause'], ['stop']]);
  });

  it('hold a resume, not the stop beside it, while a run is under way', () => {
    const onAction = vi.fn();
    render(
      <TheatreControls
        phase="paused"
        busy={false}
        runBusy
        canStart
        nativeHeld={false}
        lng="en"
        onAction={onAction}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: 'theatre.resume' }));
    fireEvent.click(screen.getByRole('button', { name: 'theatre.stop' }));

    expect(onAction.mock.calls).toEqual([['stop']]);
  });
});
