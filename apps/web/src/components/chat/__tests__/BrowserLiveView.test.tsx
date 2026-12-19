import { beforeEach, describe, expect, it, vi } from 'vitest';
import userEvent from '@testing-library/user-event';
import { createInstance } from 'i18next';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { INITIAL_LIVE_VIEW, type LiveViewControls, type LiveViewState } from '@/hooks/useLiveView';
import { captureSelection } from '@/lib/selection-assist/targets';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const mockUseLiveView = vi.hoisted(() => vi.fn());
vi.mock('@/hooks/useLiveView', async importOriginal => ({
  ...(await importOriginal<typeof import('@/hooks/useLiveView')>()),
  useLiveView: mockUseLiveView,
}));

import { BrowserLiveView } from '../BrowserLiveView';

const card = {
  takeover_id: 't-1',
  site: 'example.org',
  reason: 'sign_in' as const,
  expires_at: '2999-01-01T00:00:00Z',
};

function controls(state: Partial<LiveViewState>): LiveViewControls {
  return {
    state: { ...INITIAL_LIVE_VIEW, ...state },
    fit: vi.fn(),
    tap: vi.fn(),
    scroll: vi.fn(),
    typeText: vi.fn(),
    pressKey: vi.fn(),
    answerDialog: vi.fn(),
    finish: vi.fn(),
    cancel: vi.fn(),
  };
}

function renderView(state: Partial<LiveViewState>) {
  const live = controls(state);
  mockUseLiveView.mockReturnValue(live);
  const onEnded = vi.fn();
  const onClose = vi.fn();
  render(<BrowserLiveView card={card} onClose={onClose} onEnded={onEnded} />);
  return { live, onEnded, onClose };
}

describe('BrowserLiveView (ADR-403)', () => {
  beforeEach(() => mockUseLiveView.mockReset());

  it('carries a tap to where the finger landed on the frame', () => {
    const { live } = renderView({ status: 'live', frame: 'data:image/jpeg;base64,AAAA' });
    const image = screen.getByAltText('The page on example.org, live');
    image.getBoundingClientRect = () => ({ left: 0, top: 0, width: 200, height: 100 }) as DOMRect;

    fireEvent.click(
      screen.getByRole('button', { name: 'Tap the page on example.org where you would click' }),
      {
        clientX: 50,
        clientY: 75,
      }
    );

    expect(live.tap).toHaveBeenCalledWith(0.25, 0.75);
  });

  it('types words and presses keys for the person', async () => {
    const { live } = renderView({ status: 'live', frame: 'data:x' });

    await userEvent.type(screen.getByLabelText('Text to type'), 'ada');
    await userEvent.click(screen.getByRole('button', { name: 'Type' }));
    await userEvent.click(screen.getByRole('button', { name: 'Enter' }));
    await userEvent.click(screen.getByRole('button', { name: 'Scroll down' }));

    expect(live.typeText).toHaveBeenCalledWith('ada');
    expect(live.pressKey).toHaveBeenCalledWith('Enter');
    expect(live.scroll).toHaveBeenCalledWith(400);
    expect(screen.getByLabelText('Text to type')).toHaveValue('');
  });

  it('lets go keeping the sign-in only when asked', async () => {
    const { live } = renderView({ status: 'live', frame: 'data:x' });

    await userEvent.click(screen.getByLabelText('Keep me signed in on example.org'));
    await userEvent.click(screen.getByRole('button', { name: "I'm done" }));

    expect(live.finish).toHaveBeenCalledWith(true);
  });

  it('answers a dialog the page opened', async () => {
    const { live } = renderView({ status: 'live', frame: 'data:x', dialog: 'Leave the page?' });

    expect(screen.getByText('Leave the page?')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'OK' }));

    expect(live.answerDialog).toHaveBeenCalledWith(true);
  });

  it('hands back to the chat once the view ended done', () => {
    const { onEnded } = renderView({ status: 'ended', outcome: 'done' });

    expect(onEnded).toHaveBeenCalledTimes(1);
    expect(onEnded).toHaveBeenCalledWith('done');
    expect(screen.getByText('Done: LIA can go on with the page.')).toBeInTheDocument();
  });

  it('says why a view could not go on, and tells its card once', () => {
    const { onEnded } = renderView({ status: 'ended', outcome: 'busy' });

    expect(screen.getByText(/LIA is working on this page right now/)).toBeInTheDocument();
    expect(onEnded).toHaveBeenCalledTimes(1);
    expect(onEnded).toHaveBeenCalledWith('busy');
  });

  it('says a page that waits for nobody now as such, not as a time limit', () => {
    renderView({ status: 'ended', outcome: 'expired' });

    expect(screen.getByText(/no longer waits for you/)).toBeInTheDocument();
  });

  it('keeps what is typed away from every assist: no dictation, no AI act, no correction', async () => {
    renderView({ status: 'live', frame: 'data:x' });
    const field = screen.getByLabelText('Text to type');

    await userEvent.click(field);
    const refused = captureSelection(document, true);
    field.removeAttribute('data-selection-assist'); // the same field, its opt-out alone removed
    const served = captureSelection(document, true);

    expect(refused).toBeNull();
    expect(served).not.toBeNull(); // the witness: an ordinary field is one the assist serves
    expect(field).toHaveAttribute('autocapitalize', 'none');
    expect(field).toHaveAttribute('autocorrect', 'off');
    expect(field).toHaveAttribute('spellcheck', 'false');
  });

  it('lays the page out for the box it is shown in once that box settles', () => {
    vi.useFakeTimers();
    const observed: { notify?: () => void } = {};
    vi.stubGlobal(
      'ResizeObserver',
      class {
        constructor(callback: () => void) {
          observed.notify = callback;
        }
        observe() {}
        disconnect() {}
      }
    );
    const box = vi
      .spyOn(HTMLDivElement.prototype, 'getBoundingClientRect')
      .mockReturnValue({ width: 366, height: 602 } as DOMRect);
    try {
      const { live } = renderView({ status: 'live', frame: 'data:x' });

      act(() => observed.notify?.());
      act(() => observed.notify?.()); // a burst of changes settles into one layout
      act(() => vi.advanceTimersByTime(200));

      expect(live.fit).toHaveBeenCalledTimes(1);
      expect(live.fit).toHaveBeenCalledWith(364, 600);
    } finally {
      box.mockRestore();
      vi.unstubAllGlobals();
      vi.useRealTimers();
    }
  });
});
