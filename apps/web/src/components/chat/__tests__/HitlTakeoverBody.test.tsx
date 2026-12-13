import { describe, expect, it, vi } from 'vitest';
import userEvent from '@testing-library/user-event';
import { createInstance } from 'i18next';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { render, screen } from '@testing-library/react';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const refused = vi.hoisted(() => vi.fn());
vi.mock('@/lib/server-answer', async original => ({
  ...(await original<typeof import('@/lib/server-answer')>()),
  reportRefusedAnswer: refused,
}));

// The live view is loaded on demand: a stand-in that ends it as the person would.
vi.mock('next/dynamic', () => ({
  default: () =>
    function LiveViewStandIn({ onEnded }: { onEnded: (outcome: string) => void }) {
      return (
        <>
          {['done', 'cancelled', 'expired', 'lost', 'left', 'busy'].map(outcome => (
            <button key={outcome} type="button" onClick={() => onEnded(outcome)}>
              end the view: {outcome}
            </button>
          ))}
        </>
      );
    },
}));

import { HitlTakeoverBody } from '../HitlTakeoverBody';

const waiting = {
  takeover_id: 't-1',
  site: 'example.org',
  reason: 'sign_in',
  expires_at: '2999-01-01T00:00:00+00:00',
};

function body(overrides: Partial<Parameters<typeof HitlTakeoverBody>[0]> = {}) {
  const onAction = vi.fn();
  render(
    <HitlTakeoverBody content={waiting} answered={false} onAction={onAction} {...overrides} />
  );
  return onAction;
}

async function endTheView(outcome: string) {
  await userEvent.click(screen.getByRole('button', { name: 'Take the wheel' }));
  await userEvent.click(screen.getByRole('button', { name: `end the view: ${outcome}` }));
}

describe('HitlTakeoverBody — a page handed to the person, as a pause of the task (ADR-403)', () => {
  it('says why the page needs the person, that the task goes on by itself, and what stays private', () => {
    body();

    expect(screen.getByText(/goes on as soon as you are done/)).toBeInTheDocument();
    expect(screen.getByText(/goes to the page only/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Take the wheel' })).toBeEnabled();
  });

  it('gives the page back by itself once the person is done: the task goes on with no message to type', async () => {
    const onAction = body();

    await endTheView('done');

    expect(onAction).toHaveBeenCalledTimes(1);
    expect(onAction).toHaveBeenCalledWith('confirm', 'Done on example.org, you can go on.');
  });

  it.each(['cancelled', 'expired', 'lost'])(
    'stops the task when the view ends « %s »: the page no longer waits',
    async outcome => {
      const onAction = body();

      await endTheView(outcome);

      expect(onAction).toHaveBeenCalledTimes(1);
      expect(onAction).toHaveBeenCalledWith('cancel', 'Cancel');
    }
  );

  it.each(['left', 'busy'])(
    'answers nothing when the view ends « %s »: the page still waits, the card still opens it',
    async outcome => {
      const onAction = body();

      await endTheView(outcome);

      expect(onAction).not.toHaveBeenCalled();
      expect(screen.getByRole('button', { name: 'Take the wheel' })).toBeEnabled();
    }
  );

  it('sends the hand-back again when its answer did not leave, never reopening a page that waits no more', async () => {
    const onAction = vi.fn();
    const { rerender } = render(
      <HitlTakeoverBody content={waiting} answered={false} onAction={onAction} />
    );
    await endTheView('done');
    // The answer was on its way…
    rerender(<HitlTakeoverBody content={waiting} answered onAction={onAction} />);
    // …and did not leave: a transport error re-arms the card.
    rerender(<HitlTakeoverBody content={waiting} answered={false} onAction={onAction} />);

    expect(screen.queryByRole('button', { name: 'Take the wheel' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: "I'm done" }));

    expect(onAction).toHaveBeenCalledTimes(2);
    expect(onAction).toHaveBeenLastCalledWith('confirm', 'Done on example.org, you can go on.');
  });

  it('offers nothing to open while the answer is on its way', () => {
    body({ answered: true });

    expect(screen.queryByRole('button', { name: 'Take the wheel' })).not.toBeInTheDocument();
  });

  it('says a page that no longer waits, and offers nothing to open', () => {
    body({ content: { ...waiting, expires_at: '2000-01-01T00:00:00+00:00' } });

    expect(screen.getByText(/no longer waits for you/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Take the wheel' })).not.toBeInTheDocument();
  });

  it('draws nothing of a card it cannot read, and says so to the server', () => {
    const { container } = render(
      <HitlTakeoverBody content={{ site: 'example.org' }} answered={false} onAction={vi.fn()} />
    );

    expect(container).toBeEmptyDOMElement();
    expect(refused).toHaveBeenCalled();
  });

  it('names its button in the person’s language', async () => {
    await language.changeLanguage('fr');
    try {
      body({ content: { ...waiting, reason: 'human_check' } });

      expect(screen.getByRole('button', { name: 'Prendre la main' })).toBeEnabled();
      expect(screen.getByText(/reprend dès que tu as fini/)).toBeInTheDocument();
    } finally {
      await language.changeLanguage('en');
    }
  });
});
