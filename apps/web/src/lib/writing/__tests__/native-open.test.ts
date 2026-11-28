import { describe, expect, it } from 'vitest';
import { nameNativeSurfaces } from '../native-open';

/** Let the observer deliver the records of the mutations just made. */
const settled = () => new Promise<void>(resolve => queueMicrotask(resolve));

function host(markup: string): HTMLElement {
  const element = document.createElement('div');
  element.innerHTML = markup;
  document.body.append(element);
  return element;
}

describe('nameNativeSurfaces', () => {
  it('names the page and the composer in the person’s language', () => {
    const element = host(
      '<div role="textbox" aria-label="SuperDoc body"></div><textarea aria-label="input"></textarea>'
    );

    const stop = nameNativeSurfaces(element, 'Content', 'Text input');

    expect(element.querySelector('[role="textbox"]')).toHaveAttribute('aria-label', 'Content');
    expect(element.querySelector('textarea')).toHaveAttribute('aria-label', 'Text input');
    stop();
  });

  it('keeps a read-only textbox, but withdraws read-only from a viewed document', () => {
    // ARIA allows `aria-readonly` on a textbox; a `document` is never edited, so the
    // attribute the engine writes there in viewing mode is invalid (axe: aria-allowed-attr).
    const element = host(
      '<div role="textbox" aria-readonly="true"></div><div role="document" aria-readonly="true"></div>'
    );

    const stop = nameNativeSurfaces(element, 'Proposal', 'Text input');

    expect(element.querySelector('[role="textbox"]')).toHaveAttribute('aria-readonly', 'true');
    expect(element.querySelector('[role="document"]')).not.toHaveAttribute('aria-readonly');
    expect(element.querySelector('[role="document"]')).toHaveAttribute('aria-label', 'Proposal');
    stop();
  });

  it('repairs what the engine redraws, and nothing once stopped', async () => {
    const element = host('<div class="stage"></div>');
    const stop = nameNativeSurfaces(element, 'Proposal', 'Text input');

    const page = document.createElement('div');
    page.setAttribute('role', 'textbox');
    element.querySelector('.stage')?.append(page);
    await settled();
    expect(page).toHaveAttribute('aria-label', 'Proposal');

    // Switching to viewing turns the same node into a read-only document.
    page.setAttribute('role', 'document');
    page.setAttribute('aria-readonly', 'true');
    page.setAttribute('aria-label', 'SuperDoc body (v2)');
    await settled();
    expect(page).not.toHaveAttribute('aria-readonly');
    expect(page).toHaveAttribute('aria-label', 'Proposal');

    stop();
    page.setAttribute('aria-label', 'SuperDoc body (v2)');
    await settled();
    expect(page).toHaveAttribute('aria-label', 'SuperDoc body (v2)');
  });
});
