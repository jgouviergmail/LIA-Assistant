import { describe, expect, it, vi } from 'vitest';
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

import { BrowserTakeoverCards } from '../BrowserTakeoverCards';

const archived = {
  takeover_id: 't-1',
  site: 'example.org',
  reason: 'sign_in',
  // Still in the future: an archived card offers nothing whatever its deadline says.
  expires_at: '2999-01-01T00:00:00+00:00',
};

describe('BrowserTakeoverCards — the card an archived answer carries (ADR-403)', () => {
  it('draws nothing for an answer that handed no page', () => {
    const { container } = render(<BrowserTakeoverCards metadata={{}} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('names the site and why, and says the page waits no more', () => {
    render(<BrowserTakeoverCards metadata={{ browser_takeovers: [archived] }} />);

    expect(screen.getByRole('heading', { name: 'example.org needs you' })).toBeInTheDocument();
    expect(screen.getByText('Sign-in')).toBeInTheDocument();
    expect(screen.getByText(/no longer waits for you/)).toBeInTheDocument();
  });

  it('opens nothing: a takeover is answered on its approval card, never from the history', () => {
    render(<BrowserTakeoverCards metadata={{ browser_takeovers: [archived] }} />);

    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('leaves out a card it cannot read, says so, and still draws the others', () => {
    render(
      <BrowserTakeoverCards
        metadata={{ browser_takeovers: [{ site: 'broken.example' }, archived] }}
      />
    );

    expect(screen.getAllByTestId('browser-takeover-card')).toHaveLength(1);
    expect(refused).toHaveBeenCalled();
  });

  it('speaks French too', async () => {
    await language.changeLanguage('fr');
    try {
      render(
        <BrowserTakeoverCards
          metadata={{ browser_takeovers: [{ ...archived, reason: 'human_check' }] }}
        />
      );
      expect(
        screen.getByRole('heading', { name: 'example.org a besoin de toi' })
      ).toBeInTheDocument();
      expect(screen.getByText('Vérification humaine')).toBeInTheDocument();
    } finally {
      await language.changeLanguage('en');
    }
  });
});
