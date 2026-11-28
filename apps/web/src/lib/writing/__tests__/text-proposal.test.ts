import { afterEach, beforeAll, describe, expect, it } from 'vitest';
import type { ProposalSessionState } from '../proposal-reader';
import { TextProposalSession } from '../text-proposal';
import { installRangeGeometry, proposalEditor } from './codemirror-dom';

const INITIAL = [
  'Intro line.',
  'A typo here in the middle.',
  'Kept one.',
  'Kept two.',
  'Kept three.',
  'A line LIA removes.',
  'Closing line.',
].join('\n');
const FINAL = [
  'Intro line.',
  'A word here in the middle.',
  'Kept one.',
  'Kept two.',
  'Kept three.',
  'Closing line.',
  'A line LIA adds.',
].join('\n');

beforeAll(installRangeGeometry);

const sessions: TextProposalSession[] = [];
afterEach(() => {
  sessions.splice(0).forEach(session => session.dispose());
  document.body.replaceChildren();
});

function open(texts = { initial: INITIAL, final: FINAL }) {
  const host = document.createElement('div');
  host.className = 'writing-text-proposal';
  document.body.append(host);
  const states: ProposalSessionState[] = [];
  const session = new TextProposalSession(host, texts, 'LIA proposal', state => states.push(state));
  sessions.push(session);
  const view = proposalEditor(document);
  return { host, view, session, states, last: () => states.at(-1) };
}

describe('TextProposalSession', () => {
  it('opens on the changes, read-only, named, with their count known at once', () => {
    const { host, view, last } = open();

    expect(view.state.doc.toString()).toBe(FINAL);
    expect(view.state.readOnly).toBe(true);
    expect(last()).toMatchObject({ listed: true, withdrawable: false, edited: false });
    // Counted change by change: the word replaced, then what the diff sees in the last lines.
    expect(last()?.total).toBe(3);
    const content = host.querySelector('[role="textbox"]');
    expect(content).toHaveAttribute('aria-label', 'LIA proposal');
    expect(content).toHaveAttribute('aria-readonly', 'true');
    // Read, never typed in: a tap opens no phone keyboard.
    expect(content).toHaveAttribute('inputmode', 'none');
    // A small change reads in its line, the removed word then the added one; a removed line
    // stands where it was, above what replaced it.
    expect(host.querySelector('.cm-line del.cm-deletedText')).toHaveTextContent('typo');
    expect(host.querySelector('.cm-line .cm-changedText')).toHaveTextContent('word');
    expect(host.querySelector('.cm-deletedLine')).toHaveTextContent('A line LIA removes.');
  });

  it('shows the document before and after, then the changes again', () => {
    const { host, view, session } = open();

    session.show('initial');
    expect(view.state.doc.toString()).toBe(INITIAL);
    expect(host.querySelector('.cm-deletedChunk, .cm-deletedText, .cm-changedText')).toBeNull();

    session.show('final');
    expect(view.state.doc.toString()).toBe(FINAL);
    expect(host.querySelector('.cm-changedText')).toBeNull();

    session.show('revision');
    expect(view.state.doc.toString()).toBe(FINAL);
    expect(host.querySelector('.cm-changedText')).not.toBeNull();
  });

  it('walks the changes from the first one', async () => {
    const { view, session } = open();

    await session.first();
    const first = view.state.selection.main.head;
    await session.next();
    const second = view.state.selection.main.head;

    expect(second).toBeGreaterThan(first);
    await session.previous();
    expect(view.state.selection.main.head).toBe(first);
  });

  it('lets the person edit LIA’s text and withdraw a change under the cursor', async () => {
    const { host, view, session, last } = open();
    expect(await session.withdraw()).toBe(false);

    await session.modify();
    expect(view.state.readOnly).toBe(false);
    expect(host.querySelector('[role="textbox"]')).not.toHaveAttribute('inputmode');
    // The views are the proposal's, not the person's work in progress.
    session.show('initial');
    expect(view.state.doc.toString()).toBe(FINAL);

    const end = view.state.doc.length;
    view.dispatch({ changes: { from: end, insert: ' Mine.' }, userEvent: 'input.type' });
    expect(session.text()).toBe(`${FINAL} Mine.`);
    expect(last()).toMatchObject({ edited: true });

    const word = view.state.doc.toString().indexOf('word');
    view.dispatch({ selection: { anchor: word + 1 } });
    expect(last()).toMatchObject({ withdrawable: true });
    expect(await session.withdraw()).toBe(true);
    expect(session.text()).toContain('A typo here in the middle.');

    // Back to LIA's exact words: nothing of the person's is left to send.
    view.dispatch({
      changes: { from: 0, to: view.state.doc.length, insert: FINAL },
      userEvent: 'input.type',
    });
    expect(last()).toMatchObject({ edited: false });
  });

  it('walks and withdraws one change at a time, even inside one paragraph', async () => {
    // A paragraph of prose is one line: every change in it shares one chunk of the diff.
    const paragraph = {
      initial: 'The cat sat on the mat near the door.',
      final: 'The dog sat on the rug near the door.',
    };
    const { view, session } = open(paragraph);
    const text = () => view.state.doc.toString();

    await session.first();
    expect(text().slice(view.state.selection.main.head)).toMatch(/^dog/);
    await session.next();
    expect(text().slice(view.state.selection.main.head)).toMatch(/^rug/);
    await session.next();
    // Past the last change, the walk starts again from the first.
    expect(text().slice(view.state.selection.main.head)).toMatch(/^dog/);
    await session.previous();
    expect(text().slice(view.state.selection.main.head)).toMatch(/^rug/);

    await session.modify();
    view.dispatch({ selection: { anchor: text().indexOf('rug') + 1 } });
    expect(await session.withdraw()).toBe(true);
    // Only the change under the cursor reads as before; the other one stays proposed.
    expect(text()).toBe('The dog sat on the mat near the door.');
  });

  it('does nothing once disposed, whatever it is asked', async () => {
    const { host, session, states } = open();
    const published = states.length;

    session.dispose();
    session.dispose();
    session.show('initial');
    await session.first();
    await session.next();
    await session.modify();

    expect(host.querySelector('.cm-editor')).toBeNull();
    expect(await session.withdraw()).toBe(false);
    expect(states).toHaveLength(published);
  });
});
