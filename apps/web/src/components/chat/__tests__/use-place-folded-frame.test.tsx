import { render } from '@testing-library/react';
import { useRef } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  PLACE_FOLDED_FRAME,
  foldedSheetHeight,
  usePlaceFoldedFrame,
} from '../use-place-folded-frame';

/** jsdom lays nothing out: each element is given the height a browser would draw. */
function sized(element: HTMLElement, height: () => number): void {
  vi.spyOn(element, 'getBoundingClientRect').mockImplementation(
    () => new DOMRect(0, 0, 100, height())
  );
}

/** A sheet the browser would draw at this height. */
function sheetOf(height: number): HTMLDivElement {
  const sheet = document.createElement('div');
  sized(sheet, () => height);
  return sheet;
}

/** A fold: its summary, and what it reveals when open. */
function fold(summary: number, revealed: number, open: boolean): HTMLDetailsElement {
  const details = document.createElement('details');
  details.open = open;
  const trigger = document.createElement('summary');
  sized(trigger, () => summary);
  details.append(trigger);
  sized(details, () => (details.open ? summary + revealed : summary));
  return details;
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

describe('foldedSheetHeight', () => {
  it('is the sheet itself when every fold is closed', () => {
    const sheet = sheetOf(330);
    sheet.append(fold(44, 400, false));
    document.body.append(sheet);

    expect(foldedSheetHeight(sheet)).toBe(330);
  });

  it('takes away what each open fold reveals below its summary', () => {
    const hours = fold(44, 400, true);
    const reviews = fold(44, 250, true);
    const sheet = sheetOf(330 + 400 + 250);
    sheet.append(hours, reviews);
    document.body.append(sheet);

    expect(foldedSheetHeight(sheet)).toBe(330);
  });

  it('counts a fold inside an open fold once, and ignores a fold around the sheet', () => {
    const inner = fold(30, 100, true);
    const outer = fold(44, 400, true);
    outer.append(inner);
    const sheet = sheetOf(330 + 400);
    sheet.append(outer);
    const collection = document.createElement('details');
    collection.open = true;
    collection.append(sheet);
    document.body.append(collection);

    expect(foldedSheetHeight(sheet)).toBe(330);
  });
});

function Card({ sibling }: { sibling: string }) {
  const ref = useRef<HTMLDivElement>(null);
  usePlaceFoldedFrame(ref);
  return (
    <div>
      <div ref={ref} className="lia-place__photo" data-testid="photo" />
      <div className={sibling} data-testid="sheet" />
    </div>
  );
}

describe('usePlaceFoldedFrame', () => {
  it('holds the photo to the folded sheet, follows it, and lets it go on unmount', () => {
    const observers: RecordingObserver[] = [];
    const disconnect = vi.fn();
    class RecordingObserver implements ResizeObserver {
      readonly callback: ResizeObserverCallback;
      readonly observed: Element[] = [];
      constructor(callback: ResizeObserverCallback) {
        this.callback = callback;
        observers.push(this);
      }
      observe(target: Element): void {
        this.observed.push(target);
      }
      unobserve(): void {}
      disconnect(): void {
        disconnect();
      }
    }
    vi.stubGlobal('ResizeObserver', RecordingObserver);
    let height = 330;
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(
      () => new DOMRect(0, 0, 100, height)
    );

    const view = render(<Card sibling="lia-place__sheet" />);
    const photo = view.getByTestId('photo');
    expect(photo.style.getPropertyValue(PLACE_FOLDED_FRAME)).toBe('330px');
    expect(observers[0].observed).toEqual([view.getByTestId('sheet')]);

    height = 280;
    observers[0].callback([], observers[0]);
    expect(photo.style.getPropertyValue(PLACE_FOLDED_FRAME)).toBe('280px');

    view.unmount();
    expect(disconnect).toHaveBeenCalledTimes(1);
  });

  it('sets nothing when the photo stands beside no sheet', () => {
    const view = render(<Card sibling="lia-place__other" />);

    expect(view.getByTestId('photo').style.getPropertyValue(PLACE_FOLDED_FRAME)).toBe('');
  });
});
