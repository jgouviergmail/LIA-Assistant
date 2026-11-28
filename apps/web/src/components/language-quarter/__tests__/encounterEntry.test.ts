import { act, renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { useEncounterEntry } from '../encounterEntry';

const PAINTER = { activity: 'encounter', npc: 'resident.painter' } as const;
const CUSTOM = { activity: 'custom' } as const;

/** The quarter entered beside the painter; `open` is what the first read says of a session. */
function besideThePainter() {
  const initialProps: { open: boolean | undefined } = { open: undefined };
  return renderHook(({ open }) => useEncounterEntry('resident.painter', open), { initialProps });
}

describe('a quarter entered beside one of its characters', () => {
  it('prepares the conversation with them at once when no session is open, and only once', () => {
    const entry = besideThePainter();
    expect(entry.result.current.choice).toEqual(PAINTER);

    entry.rerender({ open: false });
    expect(entry.result.current.waitingFor).toBeNull();
    act(() => entry.result.current.startNew());
    expect(entry.result.current.choice).toBeNull();
  });

  it('keeps the character waiting behind the open session, then opens the next one on them', () => {
    const entry = besideThePainter();
    entry.rerender({ open: true });
    expect(entry.result.current.waitingFor).toBe('resident.painter');

    act(() => entry.result.current.startNew());
    expect(entry.result.current.choice).toEqual(PAINTER);
    expect(entry.result.current.waitingFor).toBeNull();
    act(() => entry.result.current.startNew());
    expect(entry.result.current.choice).toBeNull();
  });

  it('lets the waiting character go as soon as the person chooses something else', () => {
    const entry = besideThePainter();
    entry.rerender({ open: true });

    act(() => entry.result.current.choose(CUSTOM));
    expect(entry.result.current.choice).toEqual(CUSTOM);
    expect(entry.result.current.waitingFor).toBeNull();
    act(() => entry.result.current.startNew());
    expect(entry.result.current.choice).toBeNull();
  });

  it('never makes the character wait behind a session opened later, as the one prepared here', () => {
    const entry = besideThePainter();
    entry.rerender({ open: false });
    entry.rerender({ open: true });

    expect(entry.result.current.waitingFor).toBeNull();
  });
});

describe('a quarter entered at a door or from the dashboard', () => {
  it('opens on the catalogue, and nothing waits', () => {
    const entry = renderHook(() => useEncounterEntry(undefined, true));

    expect(entry.result.current.choice).toBeNull();
    expect(entry.result.current.waitingFor).toBeNull();
    act(() => entry.result.current.startNew());
    expect(entry.result.current.choice).toBeNull();
  });
});
