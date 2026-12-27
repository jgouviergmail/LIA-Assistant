/**
 * TourStepLayout — every step is three parts in one order: LIA's words, the
 * stage that shows them, what the person can choose. That order is the DOM's,
 * so it is the one a phone draws and the one a screen reader follows.
 */
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { TourStepLayout, type TourStepLayoutProps } from '../TourStepLayout';
import { TypedLine } from '../TypedLine';
import { inTour } from './tour-test-kit';

const motion = vi.hoisted(() => ({ reduced: false }));
vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => motion.reduced }));

// The companion has its own tests; here it is the place it takes.
vi.mock('../TourHost', () => ({
  TourHost: ({ line, expression }: { line: string; expression: string }) => (
    <p data-testid="host" data-expression={expression}>
      {line}
    </p>
  ),
}));

const props: TourStepLayoutProps = {
  line: 'What LIA says',
  expression: 'joy',
  title: 'The title of the step',
  lede: 'What the step is about.',
  stage: <p>what the stage plays</p>,
  stageLabel: 'A demonstration',
};

const follows = (first: Element, second: Element) =>
  Boolean(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING);

beforeEach(() => {
  motion.reduced = false;
});

describe('TourStepLayout', () => {
  it('lays the words, then the stage, then the choices, in the order they are read', () => {
    render(
      <TourStepLayout {...props}>
        <button type="button">a choice</button>
      </TourStepLayout>,
      { wrapper: inTour() }
    );

    const host = screen.getByTestId('host');
    const title = screen.getByRole('heading', { level: 2, name: props.title });
    const stage = screen.getByRole('region', { name: props.stageLabel });
    const choice = screen.getByRole('button', { name: 'a choice' });

    expect(follows(host, title)).toBe(true);
    expect(follows(title, screen.getByText(props.lede))).toBe(true);
    expect(follows(title, stage)).toBe(true);
    expect(follows(stage, choice)).toBe(true);
    expect(stage).toContainElement(screen.getByText('what the stage plays'));
  });

  it('draws no stage where the step has nothing to play, rather than an empty one', () => {
    render(
      <TourStepLayout {...props} stage={null} onReplay={vi.fn()}>
        <p>what did not come is said here</p>
      </TourStepLayout>,
      { wrapper: inTour() }
    );

    expect(screen.queryByRole('region', { name: props.stageLabel })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'onboarding.replay' })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: props.title })).toBeInTheDocument();
    expect(screen.getByText('what did not come is said here')).toBeInTheDocument();
  });

  it('gives the title what the dialogue needs to hand it the focus', () => {
    render(<TourStepLayout {...props} />, { wrapper: inTour() });

    const title = screen.getByRole('heading', { level: 2 });
    title.focus();

    expect(title).toHaveFocus();
  });

  it('hands the host its line and its face', () => {
    render(<TourStepLayout {...props} />, { wrapper: inTour() });

    expect(screen.getByTestId('host')).toHaveTextContent(props.line);
    expect(screen.getByTestId('host')).toHaveAttribute('data-expression', 'joy');
  });

  it('offers to play the stage again only where a scene can be', async () => {
    const onReplay = vi.fn();
    const { rerender } = render(<TourStepLayout {...props} />, { wrapper: inTour() });
    expect(screen.queryByRole('button', { name: 'onboarding.replay' })).not.toBeInTheDocument();

    rerender(<TourStepLayout {...props} onReplay={onReplay} />);
    await userEvent.click(screen.getByRole('button', { name: 'onboarding.replay' }));

    expect(onReplay).toHaveBeenCalledTimes(1);
  });

  describe('following a scene', () => {
    const scrolled = vi.fn();
    const original = Element.prototype.scrollIntoView;

    beforeEach(() => {
      scrolled.mockClear();
      Element.prototype.scrollIntoView = function scrollIntoView(this: Element, options) {
        scrolled(this.textContent, options);
      };
    });
    afterEach(() => {
      Element.prototype.scrollIntoView = original;
    });

    const scene = (moments: string[]) => (
      <div>
        {moments.map(moment => (
          <p key={moment} className="tour-moment">
            {moment}
          </p>
        ))}
      </div>
    );

    it('keeps the newest moment of its stage in sight when the scene moves on', () => {
      const { rerender } = render(
        <TourStepLayout {...props} stage={scene(['first'])} follow={1} />,
        { wrapper: inTour() }
      );
      // Arriving on a step shows its top: nothing is scrolled for the reader.
      expect(scrolled).not.toHaveBeenCalled();

      rerender(<TourStepLayout {...props} stage={scene(['first', 'second'])} follow={2} />);

      expect(scrolled).toHaveBeenCalledTimes(1);
      expect(scrolled).toHaveBeenCalledWith('second', { block: 'nearest', behavior: 'smooth' });
    });

    it('moves nothing for a reader who asked for less motion', () => {
      motion.reduced = true;
      const { rerender } = render(
        <TourStepLayout {...props} stage={scene(['first'])} follow={1} />,
        { wrapper: inTour() }
      );

      rerender(<TourStepLayout {...props} stage={scene(['first', 'second'])} follow={2} />);

      expect(scrolled).not.toHaveBeenCalled();
    });
  });

  it('draws no empty block where a step has nothing to choose', () => {
    const { container } = render(<TourStepLayout {...props} />, { wrapper: inTour() });

    expect(container.querySelector('.tour-extra')).toBeNull();
  });
});

describe('TypedLine', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const written = (container: HTMLElement) =>
    container.querySelector('[data-tour-typed]')?.textContent ?? '';

  it('hands the line whole to a screen reader while it is being written', () => {
    const { container } = render(<TypedLine text="Bonjour, moi c’est LIA." />);

    // One reading of the line, whole from the start; what is drawn letter by letter is not read.
    expect(
      screen.getByText('Bonjour, moi c’est LIA.', { selector: '.sr-only' })
    ).toBeInTheDocument();
    expect(container.querySelector('[data-tour-typed]')).toHaveAttribute('aria-hidden', 'true');
    expect(written(container)).toBe('');
  });

  it('writes the line to its end, then stops', () => {
    const { container } = render(<TypedLine text="Bonjour !" />);

    act(() => void vi.advanceTimersByTime(60));
    expect(written(container).length).toBeGreaterThan(0);
    expect(written(container).length).toBeLessThan('Bonjour !'.length);

    act(() => void vi.advanceTimersByTime(5_000));
    expect(written(container)).toBe('Bonjour !');
    expect(vi.getTimerCount()).toBe(0);
  });

  it('keeps the room of the whole line from the first letter', () => {
    const { container } = render(<TypedLine text="Une phrase assez longue." />);

    expect(container.querySelector('[data-tour-ghost]')).toHaveTextContent(
      'Une phrase assez longue.'
    );
  });

  it('starts over on a new line', () => {
    const { container, rerender } = render(<TypedLine text="Première." />);
    act(() => void vi.advanceTimersByTime(5_000));
    expect(written(container)).toBe('Première.');

    rerender(<TypedLine text="Seconde." />);

    expect(written(container)).toBe('');
    act(() => void vi.advanceTimersByTime(5_000));
    expect(written(container)).toBe('Seconde.');
  });

  it('is whole at once when motion is reduced', () => {
    motion.reduced = true;
    const { container } = render(<TypedLine text="Bonjour !" />);

    expect(written(container)).toBe('Bonjour !');
    expect(vi.getTimerCount()).toBe(0);
  });

  describe('with marked spans', () => {
    // « Pluie jusqu’à 11 h. » : the hour is the fact, letters 6 to 18.
    const text = 'Pluie jusqu’à 11 h. Puis 14 °C.';
    const marks = [
      [6, 18],
      [25, 30],
    ] as const;
    const marked = (container: HTMLElement, copy: string) =>
      [...container.querySelectorAll(`[${copy}] mark`)].map(mark => mark.textContent);

    it('marks them in what is drawn and in the room it keeps, and reads the line plain', () => {
      motion.reduced = true;
      const { container } = render(<TypedLine text={text} marks={marks} />);

      expect(marked(container, 'data-tour-typed')).toEqual(['jusqu’à 11 h', '14 °C']);
      expect(marked(container, 'data-tour-ghost')).toEqual(['jusqu’à 11 h', '14 °C']);
      expect(written(container)).toBe(text);
      expect(container.querySelector('.sr-only')).toHaveTextContent(text);
      expect(container.querySelector('.sr-only mark')).toBeNull();
    });

    it('marks a span as far as it is written, and no further', () => {
      const { container } = render(<TypedLine text={text} marks={marks} />);

      // Five ticks of two letters: « Pluie jusq », the mark holding its first four letters.
      act(() => void vi.advanceTimersByTime(5 * 28));

      expect(written(container)).toBe('Pluie jusq');
      expect(marked(container, 'data-tour-typed')).toEqual(['jusq']);
    });
  });
});
