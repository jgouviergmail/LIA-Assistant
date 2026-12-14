import { render } from '@testing-library/react';
import { useEffect } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { makeUser } from '@/__tests__/factories';
import type { User } from '@/lib/auth';

import { IconStyleProvider } from '../IconStyleProvider';

const { auth } = vi.hoisted(() => ({ auth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: auth }));

/** Says each of its mounts: a remount of the application below the provider says it again. */
function MountCounter({ onMount }: { onMount: () => void }) {
  useEffect(() => {
    onMount();
  }, [onMount]);
  return null;
}

function signedIn(user: User | null) {
  auth.mockReturnValue({ user, applyUserUpdate: () => false });
}

function page(onMount: () => void) {
  return (
    <IconStyleProvider>
      <MountCounter onMount={onMount} />
    </IconStyleProvider>
  );
}

describe('IconStyleProvider around the whole application', () => {
  beforeEach(() => signedIn(null));

  it('mounts the page once when the account is learnt after it (no remount on /auth/me)', () => {
    const mounted = vi.fn();
    const view = render(page(mounted));
    signedIn(makeUser({ id: 'u1' }));
    view.rerender(page(mounted));
    expect(mounted).toHaveBeenCalledTimes(1);
  });

  it('remounts what is below it when an account is left, for another or for none', () => {
    const mounted = vi.fn();
    signedIn(makeUser({ id: 'u1' }));
    const view = render(page(mounted));
    signedIn(makeUser({ id: 'u2' }));
    view.rerender(page(mounted));
    expect(mounted).toHaveBeenCalledTimes(2);
    signedIn(null);
    view.rerender(page(mounted));
    expect(mounted).toHaveBeenCalledTimes(3);
  });
});
