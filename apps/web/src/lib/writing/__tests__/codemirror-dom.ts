import { act } from '@testing-library/react';
import { EditorView } from '@codemirror/view';

/** jsdom lays nothing out: the editor's measuring reads empty rectangles. */
export function installRangeGeometry() {
  Range.prototype.getBoundingClientRect = () => new DOMRect(0, 0, 0, 0);
  Range.prototype.getClientRects = () => ({
    length: 0,
    item: () => null,
    [Symbol.iterator]: [][Symbol.iterator],
  });
}

/** The editor of the proposal open in the reader. */
export function proposalEditor(root: ParentNode = document): EditorView {
  const element = root.querySelector<HTMLElement>('.writing-text-proposal .cm-editor');
  const view = element ? EditorView.findFromDOM(element) : null;
  if (!view) throw new Error('No text proposal is open in the reader');
  return view;
}

/** Replace what the reader holds as the person typing would (the engine's own input path). */
export function typeInProposal(text: string, root: ParentNode = document) {
  const view = proposalEditor(root);
  act(() => {
    view.dispatch({
      changes: { from: 0, to: view.state.doc.length, insert: text },
      userEvent: 'input.type',
    });
  });
}
