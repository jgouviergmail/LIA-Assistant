import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import {
  LanguageDraftProvider,
  useDraftLanguage,
  useLanguageDraft,
  useLanguageDraftIfAny,
} from '../LanguageDraftProvider';

afterEach(cleanup);

type Cache = ReturnType<typeof useLanguageDraft>;

function Probe({ onCache }: { onCache: (cache: Cache) => void }) {
  onCache(useLanguageDraft());
  return null;
}

function mounted(): Cache {
  let cache: Cache | undefined;
  render(
    <LanguageDraftProvider>
      <Probe onCache={value => (cache = value)} />
    </LanguageDraftProvider>
  );
  if (!cache) throw new Error('the provider gave no cache');
  return cache;
}

function leaving(): boolean {
  const event = new Event('beforeunload', { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
}

describe('leaving the page with words typed in the quarter', () => {
  it('goes without asking while nothing was typed', () => {
    mounted();

    expect(leaving()).toBe(false);
  });

  it('asks first while a situation of the person own is half written', () => {
    const cache = mounted();
    cache.update({ custom: { language: 'it', setting: 'Al mercato', objective: '' } });

    expect(leaving()).toBe(true);
  });

  it('asks first while a reply is waiting to be sent', () => {
    const cache = mounted();
    cache.update({ reply: { attempt: 'a', text: 'Buongiorno' } });

    expect(leaving()).toBe(true);
  });

  it('asks first while answers to an exercise set are waiting to be sent', () => {
    const cache = mounted();
    cache.update({ drill: { attempt: 'a', answers: ['', 'andato'] } });

    expect(leaving()).toBe(true);
  });

  it('does not count blank space as words', () => {
    const cache = mounted();
    cache.update({
      custom: { language: 'it', setting: '  ', objective: '\n' },
      reply: { attempt: 'a', text: ' ' },
      drill: { attempt: 'a', answers: ['', ' \t'] },
    });

    expect(leaving()).toBe(false);
  });
});

describe('the practised language last chosen', () => {
  function Shown({ label }: { label: string }) {
    const language = useDraftLanguage(useLanguageDraftIfAny());
    return <output aria-label={label}>{language ?? 'none'}</output>;
  }

  it('is the same on every screen that shows it, wherever it is changed', () => {
    let cache: Cache | undefined;
    render(
      <LanguageDraftProvider>
        <Probe onCache={value => (cache = value)} />
        <Shown label="workspace" />
        <Shown label="world" />
      </LanguageDraftProvider>
    );
    expect(screen.getByLabelText('workspace').textContent).toBe('none');
    act(() => cache?.update({ language: 'de' }));
    expect(screen.getByLabelText('workspace').textContent).toBe('de');
    expect(screen.getByLabelText('world').textContent).toBe('de');
  });

  it('is nobody’s outside an account’s dashboard, without failing the screen', () => {
    render(<Shown label="preview" />);
    expect(screen.getByLabelText('preview').textContent).toBe('none');
  });
});
