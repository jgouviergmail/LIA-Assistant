/** A complete signed-in context for journeys that exercise real application hooks. */
import type { ContextType } from 'react';
import type { AuthContext } from '@/lib/auth';
import { makeTestUser } from '../../e2e/fixtures/test-user';

export function authenticatedSession(id: string): NonNullable<ContextType<typeof AuthContext>> {
  const user = makeTestUser({ id });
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
