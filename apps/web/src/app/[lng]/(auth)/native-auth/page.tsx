'use client';

/**
 * Where a native shell lands after a provider sign-in.
 *
 * OAuth cannot run inside a WebView, so the flow left for the system browser.
 * The operating system handed the shell a `lia://auth-callback?code=…` deep
 * link, and the shell navigated this WebView here — the only place that holds
 * the verifier the code is bound to.
 *
 * Nothing is shown for long: this page spends the code and moves on. It exists
 * because the exchange must happen from the WebView's own cookie jar, which the
 * browser's could never be.
 */

import { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useTranslation } from 'react-i18next';

import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { useAuth } from '@/hooks/useAuth';
import { useLocalizedRouter } from '@/hooks/useLocalizedRouter';
import { logger } from '@/lib/logger';
import { takeNativeVerifier } from '@/lib/native/shell';
import { singleUseSpender } from '@/lib/single-use';

/**
 * The code is single-use and so is the verifier: they are spent once per page
 * lifetime, whatever React mounts. A replayed effect or a page mounted anew —
 * the sign-in itself teaches the application its account — joins the exchange
 * already made, never spends a code already gone to report a failure that
 * never happened.
 */
const spendHandoff = singleUseSpender<{ mfaRequired: boolean }>();

function NativeAuthContent() {
  const router = useLocalizedRouter();
  const searchParams = useSearchParams();
  const { completeNativeSignIn } = useAuth();
  const { t } = useTranslation();
  // Derived, not stored: whether a code arrived is knowable at render, and
  // deciding it in the effect would be a setState the hooks ratchet rightly
  // refuses.
  const code = searchParams.get('code');
  const [exchangeFailed, setExchangeFailed] = useState(false);

  useEffect(() => {
    if (!code) return;
    let active = true;

    // Everything that can go wrong ends in the same place: a missing verifier
    // is a refusal the spender keeps, never a second, synchronous failure path
    // saying the same thing.
    void spendHandoff(code, () => {
      const verifier = takeNativeVerifier();
      if (!verifier) {
        // A deep link arriving with no sign-in in flight.
        throw new Error('no verifier for this handoff');
      }
      return completeNativeSignIn(code, verifier);
    }).then(
      ({ mfaRequired }) => {
        // Replaced, never pushed: the shell's back gesture walks this history,
        // and stepping back onto a code already spent would only show a failure.
        if (active) router.replace(mfaRequired ? '/login?mfa=1' : '/dashboard');
      },
      (error: unknown) => {
        if (!active) return;
        logger.error('native_sign_in_failed', error as Error, { component: 'NativeAuthPage' });
        setExchangeFailed(true);
      }
    );
    // The exchange cannot be undone: a departed view ignores its answer, the
    // page mounted after it reads the same one.
    return () => {
      active = false;
    };
  }, [code, completeNativeSignIn, router]);

  if (!code || exchangeFailed) {
    return (
      <div className="text-center space-y-4">
        <p className="text-sm text-muted-foreground">{t('auth.oauth.error_message')}</p>
        <button
          type="button"
          onClick={() => router.push('/login')}
          className="text-sm font-semibold text-primary underline underline-offset-4"
        >
          {t('auth.mfa.back_to_login')}
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-4 py-12">
      <LoadingSpinner />
      <p className="text-sm text-muted-foreground">{t('auth.oauth.connecting')}</p>
    </div>
  );
}

export default function NativeAuthPage() {
  // `useSearchParams` needs a boundary or the production build fails
  // prerendering this route — the same requirement `/{lng}/share` documents.
  return (
    <Suspense fallback={<LoadingSpinner />}>
      <NativeAuthContent />
    </Suspense>
  );
}
