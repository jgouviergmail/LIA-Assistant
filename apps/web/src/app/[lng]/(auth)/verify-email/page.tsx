'use client';

import { useEffect, useRef, useState, Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { CheckCircle2, XCircle } from '@/lib/icons';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { Button } from '@/components/ui/button';
import { ApiError, apiClient } from '@/lib/api-client';
import { useTranslation } from 'react-i18next';

type VerificationResult =
  | { token: string; status: 'success'; isActive: boolean }
  | { token: string; status: 'error'; message: string | null };

function VerifyEmailContent() {
  const searchParams = useSearchParams();
  const { t } = useTranslation();
  const token = searchParams.get('token');
  const [result, setResult] = useState<VerificationResult | null>(null);
  // Only this page lifetime remembers the outcome: never persist verification tokens.
  const requests = useRef(new Map<string, Promise<boolean>>());

  useEffect(() => {
    if (!token) return;
    let active = true;
    let pending = requests.current.get(token);
    if (!pending) {
      // The server consumes this token. Effect replays join the SAME request,
      // including after it settled; changing the translation must never send it again.
      pending = apiClient
        .post<{ is_active?: boolean }>(`/auth/verify-email?token=${encodeURIComponent(token)}`)
        .then(verified => Boolean(verified?.is_active));
      requests.current.set(token, pending);
    }

    void pending.then(
      isActive => {
        if (active) setResult({ token, status: 'success', isActive });
      },
      (error: unknown) => {
        if (!active) return;
        const message =
          error instanceof ApiError && error.status === 401
            ? null
            : error instanceof Error
              ? error.message
              : null;
        setResult({ token, status: 'error', message });
      }
    );
    // Aborting cannot undo consumption on the server. Ignore a departed view;
    // a replay can still observe the original request's explicit result.
    return () => {
      active = false;
    };
  }, [token]);

  const current = result?.token === token ? result : null;

  if (token && !current) {
    return (
      <div className="text-center space-y-6">
        <div className="flex justify-center">
          <LoadingSpinner size="2xl" />
        </div>
        <h1 className="text-2xl font-bold">{t('auth.verify_email.loading_title')}</h1>
        <p className="text-muted-foreground">{t('auth.verify_email.loading_message')}</p>
      </div>
    );
  }

  if (current?.status === 'success') {
    return (
      <div className="text-center space-y-6">
        <div className="flex justify-center">
          <CheckCircle2 className="h-16 w-16 text-success" />
        </div>
        <h1 className="text-2xl font-bold text-success">{t('auth.verify_email.success_title')}</h1>
        <p className="text-muted-foreground">
          {current.isActive
            ? t('auth.verify_email.success_message_active')
            : t('auth.verify_email.success_message')}
        </p>
        <p className="text-sm text-muted-foreground">
          {current.isActive
            ? t('auth.verify_email.success_hint_active')
            : t('auth.verify_email.success_hint')}
        </p>
        <Button asChild className="mt-4">
          <Link href="/login">{t('auth.verify_email.back_to_login')}</Link>
        </Button>
      </div>
    );
  }

  // Error state
  const errorMessage =
    current?.status === 'error'
      ? current.message || t('auth.verify_email.error_invalid_token')
      : t('auth.verify_email.error_missing_token');
  return (
    <div className="text-center space-y-6">
      <div className="flex justify-center">
        <XCircle className="h-16 w-16 text-destructive" />
      </div>
      <h1 className="text-2xl font-bold text-destructive">{t('auth.verify_email.error_title')}</h1>
      <p className="text-muted-foreground">{errorMessage}</p>
      <div className="flex flex-col gap-3 sm:flex-row sm:justify-center">
        <Button variant="outline" asChild>
          <Link href="/login">{t('auth.verify_email.back_to_login')}</Link>
        </Button>
        <Button asChild>
          <Link href="/register">{t('auth.verify_email.create_account')}</Link>
        </Button>
      </div>
    </div>
  );
}

/** Suspense fallback — localised like every other user-facing string. */
function VerifyEmailFallback() {
  const { t } = useTranslation();
  return (
    <div className="text-center space-y-6">
      <div className="flex justify-center">
        <LoadingSpinner size="2xl" />
      </div>
      <h1 className="text-2xl font-bold">{t('common.loading')}</h1>
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<VerifyEmailFallback />}>
      <VerifyEmailContent />
    </Suspense>
  );
}
