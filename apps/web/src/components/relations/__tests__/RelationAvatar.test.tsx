/**
 * RelationAvatar — the contact's photo when the address book holds one (owner request
 * 2026-12-05), the initials otherwise.
 *
 * What must hold:
 * - nothing is asked before the avatar is on screen, and a face is asked once for the page's
 *   life (a card and its detail share it);
 * - a photo is drawn whole in the circle; no photo (404), an answer that is not a picture, or a
 *   picture the browser cannot draw leaves the initials, never an empty circle;
 * - a refusal that is not « no photo » is not kept: the next avatar asks again;
 * - without a session nothing is asked at all.
 *
 * The photos' cache lives for the page (a module), so each case names its own person.
 */

import { type ContextType, type ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';

import { act, fireEvent, renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { ApiError, apiClient } from '@/lib/api-client';
import { AuthContext, type User } from '@/lib/auth';

import { RelationAvatar } from '../RelationAvatar';

/** An observer the test makes fire: the avatar asks its photo once it is on screen. */
class Watcher implements IntersectionObserver {
  static all: Watcher[] = [];
  readonly root = null;
  readonly rootMargin = '';
  readonly scrollMargin = '';
  readonly thresholds: ReadonlyArray<number> = [];
  private watched: Element[] = [];

  constructor(private readonly callback: IntersectionObserverCallback) {
    Watcher.all.push(this);
  }

  observe(element: Element): void {
    this.watched.push(element);
  }

  unobserve(): void {}

  disconnect(): void {
    this.watched = [];
  }

  takeRecords(): IntersectionObserverEntry[] {
    return [];
  }

  /** Everything this observer watches comes on screen. */
  show(): void {
    const entries = this.watched.map((target): IntersectionObserverEntry => {
      const box = target.getBoundingClientRect();
      return {
        target,
        isIntersecting: true,
        intersectionRatio: 1,
        boundingClientRect: box,
        intersectionRect: box,
        rootBounds: null,
        time: 0,
      };
    });
    if (entries.length > 0) this.callback(entries, this);
  }
}

function session(id: string): NonNullable<ContextType<typeof AuthContext>> {
  const user: User = {
    id,
    email: `${id}@example.test`,
    is_active: true,
    is_verified: true,
    is_superuser: false,
    memory_enabled: true,
    execution_mode: 'pipeline',
    voice_enabled: false,
    voice_mode_enabled: false,
    voice_stt_mode: 'local',
    tokens_display_enabled: false,
    debug_panel_enabled: false,
    response_display_mode: 'streaming',
    onboarding_completed: true,
  };
  return {
    user,
    isLoading: false,
    login: async () => ({ user, mfaRequired: false, mfaToken: null }),
    verifyMfa: async () => user,
    register: async () => user,
    logout: async () => {},
    initiateGoogleOAuth: async () => {},
    completeNativeSignIn: async () => ({ mfaRequired: false }),
    refreshUser: async () => true,
    applyUserUpdate: () => true,
  };
}

function signedIn(children: ReactNode) {
  return <AuthContext.Provider value={session('account-one')}>{children}</AuthContext.Provider>;
}

/** Every avatar drawn so far comes on screen. */
function showAll() {
  act(() => {
    for (const watcher of Watcher.all) watcher.show();
  });
}

const face = new Blob([new Uint8Array([137, 80, 78, 71])], { type: 'image/png' });
let getBlob: MockInstance<typeof apiClient.getBlob>;

beforeEach(() => {
  Watcher.all = [];
  vi.stubGlobal('IntersectionObserver', Watcher);
  let made = 0;
  vi.spyOn(URL, 'createObjectURL').mockImplementation(() => `blob:face-${(made += 1)}`);
  getBlob = vi.spyOn(apiClient, 'getBlob');
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('RelationAvatar', () => {
  it('asks nothing before it is on screen, then draws the face whole', async () => {
    getBlob.mockResolvedValue(face);
    const { container } = renderWithProviders(signedIn(<RelationAvatar name="Ada Lovelace" />));
    expect(screen.getByText('AL')).toBeInTheDocument();
    expect(getBlob).not.toHaveBeenCalled();

    showAll();

    await waitFor(() =>
      expect(container.querySelector('[data-relation-photo="shown"] img')).toBeInTheDocument()
    );
    expect(getBlob).toHaveBeenCalledWith('/relations/photo', { params: { name: 'Ada Lovelace' } });
    const image = container.querySelector('img');
    expect(image).toHaveAttribute('src', 'blob:face-1');
    // Decorative: the name is written beside it.
    expect(image).toHaveAttribute('alt', '');
    expect(screen.queryByText('AL')).not.toBeInTheDocument();
  });

  it('asks a face once for the page: a card and its detail share it', async () => {
    getBlob.mockResolvedValue(face);
    const { container } = renderWithProviders(
      signedIn(
        <>
          <RelationAvatar name="Grace Hopper" />
          <RelationAvatar name="Grace Hopper" size="lg" />
        </>
      )
    );
    showAll();
    await waitFor(() =>
      expect(container.querySelectorAll('[data-relation-photo="shown"]')).toHaveLength(2)
    );
    expect(getBlob).toHaveBeenCalledTimes(1);
  });

  it('keeps the initials when the address book holds no photo, and asks no more', async () => {
    getBlob.mockRejectedValue(new ApiError('not_found', 404));
    const first = renderWithProviders(signedIn(<RelationAvatar name="Alan Turing" />));
    showAll();
    await waitFor(() => expect(getBlob).toHaveBeenCalledTimes(1));
    expect(screen.getByText('AT')).toBeInTheDocument();
    expect(first.container.querySelector('img')).not.toBeInTheDocument();
    first.unmount();

    // Seen again later in the page: « no photo » is an answer, it is not asked twice.
    renderWithProviders(signedIn(<RelationAvatar name="Alan Turing" />));
    showAll();
    expect(await screen.findByText('AT')).toBeInTheDocument();
    expect(getBlob).toHaveBeenCalledTimes(1);
  });

  it('asks again after a refusal that is not « no photo »', async () => {
    getBlob.mockRejectedValueOnce(new ApiError('unavailable', 503)).mockResolvedValue(face);
    const first = renderWithProviders(signedIn(<RelationAvatar name="Edsger Dijkstra" />));
    showAll();
    await waitFor(() => expect(getBlob).toHaveBeenCalledTimes(1));
    expect(screen.getByText('ED')).toBeInTheDocument();
    first.unmount();

    const second = renderWithProviders(signedIn(<RelationAvatar name="Edsger Dijkstra" />));
    showAll();
    await waitFor(() =>
      expect(second.container.querySelector('[data-relation-photo="shown"]')).toBeInTheDocument()
    );
    expect(getBlob).toHaveBeenCalledTimes(2);
  });

  it('draws no face from an answer that is not a picture', async () => {
    getBlob.mockResolvedValue(new Blob(['<html></html>'], { type: 'text/html' }));
    const { container } = renderWithProviders(signedIn(<RelationAvatar name="Barbara Liskov" />));
    showAll();
    await waitFor(() => expect(getBlob).toHaveBeenCalledTimes(1));
    expect(await screen.findByText('BL')).toBeInTheDocument();
    expect(container.querySelector('img')).not.toBeInTheDocument();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });

  it('brings the initials back when the browser cannot draw the picture', async () => {
    getBlob.mockResolvedValue(face);
    const { container } = renderWithProviders(signedIn(<RelationAvatar name="John Backus" />));
    showAll();
    await waitFor(() => expect(container.querySelector('img')).toBeInTheDocument());
    const image = container.querySelector('img');
    if (!image) throw new Error('The face must be drawn before it can fail');

    fireEvent.error(image);

    expect(screen.getByText('JB')).toBeInTheDocument();
    expect(container.querySelector('img')).not.toBeInTheDocument();
    expect(container.querySelector('[data-relation-photo]')).not.toBeInTheDocument();
  });

  it('asks nothing without a session', () => {
    renderWithProviders(<RelationAvatar name="Ken Thompson" />);
    showAll();
    expect(screen.getByText('KT')).toBeInTheDocument();
    expect(getBlob).not.toHaveBeenCalled();
  });
});
