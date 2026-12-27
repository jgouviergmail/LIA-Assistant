/**
 * The demo access page (owner's direction of 2026-12-20): what the demo is, the four things to
 * know BEFORE its button, the nine rules and the capability lists folded beside them, why it
 * asks for an e-mail address (with the code that proves it), and the screens a visitor can try
 * there — only those the demonstrator offers.
 */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/components/landing/home/HeroCompanion', () => ({
  HeroCompanion: () => <div data-testid="hero-companion" />,
}));
// `vi.mock` is hoisted above every constant: its spy must be hoisted with it.
const { trackShowroomEvent } = vi.hoisted(() => ({ trackShowroomEvent: vi.fn() }));
vi.mock('@/lib/product-telemetry', () => ({ trackShowroomEvent }));

import { DemoAvailabilityProvider } from '@/hooks/useDemoAvailability';

import { DemoAccessHero } from '../DemoAccessHero';
import { DemoCaptureMosaic, type MosaicCapture } from '../DemoCaptureMosaic';

const PURGE_CODE =
  'https://github.com/jgouviergmail/LIA-Assistant/blob/main/apps/api/src/infrastructure/scheduler/demo_account_purge.py';

const fetchMock = vi.fn();

function answer(body: unknown): void {
  fetchMock.mockResolvedValue({ ok: true, json: () => Promise.resolve(body) });
}

const OPEN = {
  enabled: true,
  url: 'https://demo.example/register',
  capabilities: {
    memory: { enabled: true, family: 'remember' },
    theatre: { enabled: false, family: 'practice' },
  },
};

function capture(key: string, requires: string | null): MosaicCapture {
  return {
    key,
    requires,
    label: `Caption ${key}`,
    name: `Enlarge: Caption ${key}`,
    src: `/screenshots/${key}.png`,
    stageSrc: `/screenshots/variants/${key}-1024.webp`,
    srcSet: `/screenshots/variants/${key}-640.webp 640w`,
    thumbSrc: `/screenshots/variants/${key}-256.webp`,
    width: 1600,
    height: 1000,
  };
}

const CAPTURES = [
  capture('chat', null),
  capture('memory', 'memory'),
  capture('theatre', 'theatre'),
];

beforeEach(() => {
  fetchMock.mockReset();
  trackShowroomEvent.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('DemoCaptureMosaic', () => {
  function renderMosaic() {
    return render(
      <DemoAvailabilityProvider>
        <DemoCaptureMosaic captures={CAPTURES} />
      </DemoAvailabilityProvider>
    );
  }

  it('shows only the screens the demonstrator offers', async () => {
    answer(OPEN);
    renderMosaic();

    await screen.findByRole('button', { name: 'Enlarge: Caption memory' });
    expect(screen.getByRole('button', { name: 'Enlarge: Caption chat' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Enlarge: Caption theatre' })).toBeNull();
  });

  it('keeps only the screens every instance has while the demonstrator is paused', async () => {
    answer({ enabled: false, url: null, capabilities: null });
    renderMosaic();

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(screen.getByRole('button', { name: 'Enlarge: Caption chat' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Enlarge: Caption memory' })).toBeNull();
  });

  it('opens a screen full size, moves with the arrows and closes on Escape', async () => {
    answer(OPEN);
    renderMosaic();

    fireEvent.click(await screen.findByRole('button', { name: 'Enlarge: Caption chat' }));
    expect(screen.getByRole('dialog', { name: 'Caption chat' })).toBeInTheDocument();

    fireEvent.keyDown(document, { key: 'ArrowRight' });
    expect(screen.getByRole('dialog', { name: 'Caption memory' })).toBeInTheDocument();

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('DemoAccessHero', () => {
  async function renderHero() {
    return render(
      <DemoAvailabilityProvider>{await DemoAccessHero({ lng: 'fr' })}</DemoAvailabilityProvider>
    );
  }

  it('says the four things to know before its button, the nine rules folded', async () => {
    answer(OPEN);
    const { container } = await renderHero();

    expect(
      screen.getByRole('heading', { level: 1, name: 'Essaie LIA en vrai' })
    ).toBeInTheDocument();
    const facts = within(screen.getByRole('list', { name: 'Bon à savoir avant d’entrer' }));
    expect(facts.getAllByRole('listitem')).toHaveLength(4);

    const button = await screen.findByRole('link', { name: /Ouvrir la démo/ });
    const factsList = screen.getByRole('list', { name: 'Bon à savoir avant d’entrer' });
    // DOCUMENT_POSITION_FOLLOWING: the button comes after what must be known.
    expect(
      factsList.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    const rules = container.querySelector('details[data-testid="demo-rules"]');
    if (!rules) throw new Error('the nine rules are drawn, folded');
    expect(rules.hasAttribute('open')).toBe(false);
    expect(rules.querySelectorAll('li')).toHaveLength(9);
    expect(rules.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('opens the demonstrator in a new tab and counts the click', async () => {
    answer(OPEN);
    await renderHero();

    const button = await screen.findByRole('link', { name: /Ouvrir la démo/ });
    expect(button).toHaveAttribute('href', 'https://demo.example/register');
    expect(button).toHaveAttribute('target', '_blank');
    fireEvent.click(button);
    expect(trackShowroomEvent).toHaveBeenCalledWith('demo_live_clicked');
  });

  it('says why it asks for an e-mail address and links the code that erases it', async () => {
    answer(OPEN);
    await renderHero();

    expect(screen.getByRole('heading', { name: 'Pourquoi ton e-mail ?' })).toBeInTheDocument();
    expect(screen.getByText(/vérifier que tu es une vraie personne/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Le vérifier dans le code' })).toHaveAttribute(
      'href',
      PURGE_CODE
    );
  });

  it('greys its button as « Démo en pause » while the demonstrator is off', async () => {
    answer({ enabled: false, url: null, capabilities: null });
    await renderHero();

    const paused = await screen.findByRole('button', { name: 'Démo en pause' });
    expect(paused).toHaveAttribute('aria-disabled', 'true');
    expect(screen.queryByRole('link', { name: /Ouvrir la démo/ })).toBeNull();
    expect(screen.getByText(/La démo n’est pas accessible pour le moment/)).toBeInTheDocument();
  });
});
