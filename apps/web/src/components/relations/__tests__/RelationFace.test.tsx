/**
 * A relationship's face (owner requests 2026-12-05, 2026-12-11): the photo and the job line
 * the person's own address book holds, read ONCE per person for the page's life.
 *
 * What must hold:
 * - nothing is asked before the card is on screen, then ONE read gives both the photo (drawn in
 *   the avatar) and « Organisation – Poste » under the name;
 * - a card and its detail share that read;
 * - an empty face keeps the initials and writes no line, and is not asked again;
 * - a failure is not kept: the next card to show that person asks again;
 * - an answer that is not a picture draws no photo, and without a session nothing is asked.
 *
 * The faces' cache lives for the page (a module), so each case names its own person.
 */

import { type ContextType, type ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';

import { act, renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { useRelationFace, type RelationSummary } from '@/hooks/useRelations';
import { ApiError, apiClient } from '@/lib/api-client';
import { AuthContext, type User } from '@/lib/auth';

import { RelationCardList } from '../RelationCardList';

/** An observer the test makes fire: a card asks its face once it is on screen. */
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

/** Every card drawn so far comes on screen. */
function showAll() {
  act(() => {
    for (const watcher of Watcher.all) watcher.show();
  });
}

function relation(name: string): RelationSummary {
  return {
    display_name: name,
    identity_confidence: 'exact',
    open_loops_count: 1,
    calls_count: 0,
    peer_messages_count: 0,
    last_interaction_at: null,
    is_favorite: false,
    is_peer: false,
  };
}

function list(name: string) {
  return (
    <RelationCardList relations={[relation(name)]} onOpen={vi.fn()} onToggleFavorite={vi.fn()} />
  );
}

/** What the detail's header reads: the same face, the header being always on screen. */
function HeaderFace({ name }: { name: string }) {
  const face = useRelationFace(name, true);
  return <p>{face ? `header:${face.organization}` : 'header:none'}</p>;
}

const PNG = 'iVBORw0KGgo=';
let get: MockInstance<typeof apiClient.get>;

beforeEach(() => {
  Watcher.all = [];
  vi.stubGlobal('IntersectionObserver', Watcher);
  get = vi.spyOn(apiClient, 'get');
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('the face of a relationship', () => {
  it('asks nothing before the card is on screen, then shows its photo and job line', async () => {
    get.mockResolvedValue({
      organization: 'Acme',
      occupation: 'Directrice commerciale',
      photo: { mime_type: 'image/png', data: PNG },
    });
    const { container } = renderWithProviders(signedIn(list('Ada Lovelace')));
    expect(get).not.toHaveBeenCalled();

    showAll();

    expect(await screen.findByText('Acme – Directrice commerciale')).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith('/relations/face', { params: { name: 'Ada Lovelace' } });
    const image = container.querySelector('[data-relation-photo="shown"] img');
    expect(image).toHaveAttribute('src', `data:image/png;base64,${PNG}`);
    // The line is stated whole on hover when the card cuts it.
    expect(screen.getByText('Acme – Directrice commerciale')).toHaveAttribute(
      'title',
      'Acme – Directrice commerciale'
    );
  });

  it('asks a face once for the page: a card and its detail share it', async () => {
    get.mockResolvedValue({ organization: 'Navy', occupation: null, photo: null });
    renderWithProviders(
      signedIn(
        <>
          {list('Grace Hopper')}
          <HeaderFace name="Grace Hopper" />
        </>
      )
    );
    showAll();

    expect(await screen.findByText('Navy')).toBeInTheDocument();
    expect(await screen.findByText('header:Navy')).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(1);
  });

  it('keeps the initials and writes no line for an empty face, asked once', async () => {
    get.mockResolvedValue({ organization: null, occupation: null, photo: null });
    const first = renderWithProviders(signedIn(list('Alan Turing')));
    showAll();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    expect(screen.getByText('AT')).toBeInTheDocument();
    expect(first.container.querySelector('img')).not.toBeInTheDocument();
    first.unmount();

    // Seen again later in the page: an empty face is an answer, it is not asked twice.
    renderWithProviders(signedIn(list('Alan Turing')));
    showAll();
    expect(await screen.findByText('AT')).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(1);
  });

  it('asks again after a failure, never keeping it as an empty face', async () => {
    get
      .mockRejectedValueOnce(new ApiError('unavailable', 503))
      .mockResolvedValue({ organization: 'CWI', occupation: null, photo: null });
    const first = renderWithProviders(signedIn(list('Edsger Dijkstra')));
    showAll();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    expect(screen.queryByText('CWI')).not.toBeInTheDocument();
    first.unmount();

    renderWithProviders(signedIn(list('Edsger Dijkstra')));
    showAll();
    expect(await screen.findByText('CWI')).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('draws no photo from an answer that is not a picture', async () => {
    get.mockResolvedValue({
      organization: 'MIT',
      occupation: null,
      photo: { mime_type: 'text/html', data: 'PGh0bWw+' },
    });
    const { container } = renderWithProviders(signedIn(list('Barbara Liskov')));
    showAll();

    expect(await screen.findByText('MIT')).toBeInTheDocument();
    expect(screen.getByText('BL')).toBeInTheDocument();
    expect(container.querySelector('img')).not.toBeInTheDocument();
  });

  it('shows nothing of an answer it cannot read', async () => {
    get.mockResolvedValue({ organization: 42 });
    renderWithProviders(signedIn(list('John Backus')));
    showAll();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    expect(screen.getByText('JB')).toBeInTheDocument();
    expect(screen.queryByText('42')).not.toBeInTheDocument();
  });

  it('asks nothing without a session', () => {
    renderWithProviders(list('Ken Thompson'));
    showAll();
    expect(screen.getByText('KT')).toBeInTheDocument();
    expect(get).not.toHaveBeenCalled();
  });
});
