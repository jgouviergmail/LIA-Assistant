'use client';

import { useHydrated } from '@/hooks/useHydrated';

import { FormEvent, useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useLocalizedRouter } from '@/hooks/useLocalizedRouter';
import { getLanguageFromPath, buildLocalizedPath } from '@/utils/i18n-path-utils';
import { useAuth } from '@/hooks/useAuth';
import { useAuthFeatures } from '@/hooks/useWebAuthn';
import { useTurnstileDoor } from '@/hooks/useTurnstileDoor';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { logger } from '@/lib/logger';
import { turnstileErrorKey } from '@/lib/turnstile';
import { useTranslation } from 'react-i18next';
import { TurnstileWidget } from './TurnstileWidget';
import { getBrowserTimezone, formatTimezoneDisplay } from '@/utils/timezone';
import { getBrowserLanguageForBackend } from '@/utils/locale-mapping';
import { validatePassword, getPasswordRequirementChecks } from '@/lib/password-validation';
import { Check, X } from '@/lib/icons';

/**
 * i18n key for a failed registration.
 *
 * The backend answers a structured `detail.error` rather than a sentence, so
 * an explicable refusal stays explicable in six languages: the demonstrator's
 * daily ceiling, a refused or unavailable bot check (ADR-364). Anything else — a
 * network drop, a duplicate address, a 500 — keeps the generic message: a
 * visitor cannot act on those, and inventing a specific cause would be worse
 * than saying nothing precise.
 */
export function registrationErrorKey(error: unknown): string {
  const detail = (error as { data?: { detail?: { error?: unknown } } })?.data?.detail;
  const code = typeof detail?.error === 'string' ? detail.error : undefined;

  if (code === 'demo_signup_limit_reached') return 'auth.errors.demo_signup_limit_reached';
  return turnstileErrorKey(error) ?? 'auth.errors.registration_failed';
}

export function RegisterForm() {
  const router = useLocalizedRouter();
  const pathname = usePathname();
  const currentLang = getLanguageFromPath(pathname);
  const { register } = useAuth();
  // A public demonstrator enforces the terms server-side; without this the
  // form cannot even ask, and every registration fails on `terms_accepted`.
  const { features } = useAuthFeatures();
  const termsRequired = features?.terms_required ?? false;
  const { t } = useTranslation();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(false);
  const [termsAccepted, setTermsAccepted] = useState(false);
  const hydrated = useHydrated();
  const timezone = hydrated ? getBrowserTimezone() : null;
  const language = hydrated ? getBrowserLanguageForBackend() : null;
  const [error, setError] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const botCheck = useTurnstileDoor('register');

  // Detect timezone and language on mount
  useEffect(() => {
    const detectedTimezone = getBrowserTimezone();
    if (detectedTimezone) {
      logger.info('Timezone detected', { timezone: detectedTimezone, component: 'RegisterForm' });
    }

    const detectedLanguage = getBrowserLanguageForBackend();
    if (detectedLanguage) {
      logger.info('Language detected', { language: detectedLanguage, component: 'RegisterForm' });
    }
  }, []);

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    // While a registration is in flight the fields are read-only and the busy button refuses
    // Enter's implicit submission; a submit that reaches the form all the same is refused here.
    if (isLoading) return;
    setError('');

    if (password !== confirmPassword) {
      setError(t('auth.errors.passwords_mismatch'));
      return;
    }

    if (termsRequired && !termsAccepted) {
      setError(t('auth.errors.terms_not_accepted'));
      return;
    }

    const validationResult = validatePassword(password, t);
    if (!validationResult.isValid) {
      setError(validationResult.errors[0]);
      return;
    }

    if (!botCheck.ready) {
      // Waiting cannot load a widget that failed: say which it is.
      setError(t(botCheck.failed ? 'auth.turnstile.load_failed' : 'auth.turnstile.required'));
      return;
    }

    setIsLoading(true);

    try {
      await register(
        email,
        password,
        name,
        rememberMe,
        timezone || undefined,
        language || undefined,
        termsRequired ? termsAccepted : undefined,
        botCheck.token
      );
      router.push('/registration-success');
    } catch (err) {
      logger.error('Register error', err as Error, {
        component: 'RegisterForm',
        email,
        timezone,
        language,
      });
      // A refusal the visitor can act on must say so. Collapsing every failure
      // into "registration failed" told someone who hit the demonstrator's
      // daily ceiling nothing at all — not that it is full, not that it
      // reopens, not when. The backend ships a CODE; the sentence is resolved
      // here, in the visitor's language.
      setError(t(registrationErrorKey(err)));
    } finally {
      setIsLoading(false);
      // The API spent the token, whatever it answered (ADR-364).
      botCheck.spent();
    }
  };

  return (
    <Card>
      <form onSubmit={handleSubmit} className="p-6 space-y-4">
        {error && (
          <div className="p-3 rounded-lg bg-destructive/10 border border-destructive/30">
            <p className="text-sm text-destructive">{error}</p>
          </div>
        )}

        <Input
          label={t('auth.full_name_label')}
          type="text"
          value={name}
          onChange={e => setName(e.target.value)}
          placeholder={t('auth.full_name_placeholder')}
          autoComplete="name"
          // Read-only, never disabled, while the registration it submitted is in
          // flight: Enter in a field submits, and that field keeps the focus.
          readOnly={isLoading}
        />

        <Input
          label={t('auth.email_label')}
          type="email"
          value={email}
          onChange={e => setEmail(e.target.value)}
          placeholder={t('auth.email_placeholder')}
          required
          autoComplete="email"
          readOnly={isLoading}
        />

        <Input
          label={t('auth.password_label')}
          type="password"
          value={password}
          onChange={e => setPassword(e.target.value)}
          placeholder={t('auth.password_placeholder')}
          required
          autoComplete="new-password"
          readOnly={isLoading}
        />

        {/* Password requirements checklist */}
        {password.length > 0 && (
          <div className="space-y-1 text-xs">
            {getPasswordRequirementChecks(password, t).map((req, idx) => (
              <div
                key={idx}
                className={`flex items-center gap-1.5 ${
                  req.met ? 'text-success' : 'text-muted-foreground'
                }`}
              >
                {req.met ? <Check className="h-3 w-3" /> : <X className="h-3 w-3" />}
                <span>{req.label}</span>
              </div>
            ))}
          </div>
        )}

        <Input
          label={t('auth.confirm_password_label')}
          type="password"
          value={confirmPassword}
          onChange={e => setConfirmPassword(e.target.value)}
          placeholder={t('auth.password_placeholder')}
          required
          autoComplete="new-password"
          readOnly={isLoading}
        />

        {/* Timezone detection info */}
        {timezone && (
          <div className="p-2 text-xs text-muted-foreground bg-muted rounded-lg">
            💡 {t('auth.timezone_detected')}: {formatTimezoneDisplay(timezone)}
          </div>
        )}

        {/* Remember Me checkbox */}
        <div className="flex items-center">
          <Checkbox
            id="remember-me-register"
            name="remember-me"
            // aria-labelledby: same rationale as the login form (F012) — the
            // htmlFor/id association is real but invisible to static analysis.
            aria-labelledby="remember-me-register-label"
            checked={rememberMe}
            // Busy, never disabled: Enter on a box submits the form and it keeps the focus.
            aria-disabled={isLoading || undefined}
            onChange={e => {
              if (!isLoading) setRememberMe(e.target.checked);
            }}
          />
          <label
            id="remember-me-register-label"
            htmlFor="remember-me-register"
            className="ml-2 block text-sm text-foreground"
          >
            {t('auth.remember_me')}
          </label>
        </div>

        {termsRequired && (
          <div className="flex items-start">
            <Checkbox
              id="terms-accepted-register"
              // aria-labelledby: same rationale as the fields above (F012) —
              // the htmlFor/id association is real but invisible to static
              // analysis.
              aria-labelledby="terms-accepted-register-label"
              checked={termsAccepted}
              aria-disabled={isLoading || undefined}
              onChange={e => {
                if (!isLoading) setTermsAccepted(e.target.checked);
              }}
              aria-required="true"
              className="mt-1"
            />
            <label
              id="terms-accepted-register-label"
              htmlFor="terms-accepted-register"
              className="ml-2 block text-sm text-foreground"
            >
              {t('auth.terms.accept_prefix')}{' '}
              <Link
                href={buildLocalizedPath('/terms', currentLang)}
                target="_blank"
                rel="noopener noreferrer"
                className="underline underline-offset-4 hover:text-foreground"
              >
                {t('auth.terms.link_label')}
              </Link>
            </label>
          </div>
        )}

        {botCheck.siteKey && (
          <TurnstileWidget
            siteKey={botCheck.siteKey}
            action="register"
            onToken={botCheck.onToken}
            onFailure={botCheck.onFailure}
            resetSignal={botCheck.resetSignal}
          />
        )}

        <Button type="submit" className="w-full" isLoading={isLoading}>
          {t('auth.register_button')}
        </Button>

        <p className="text-xs text-center text-muted-foreground mt-3">
          {t('auth.register.terms_prefix')}{' '}
          <Link
            href={buildLocalizedPath('/terms', currentLang)}
            className="underline hover:text-foreground"
          >
            {t('auth.register.terms_link')}
          </Link>{' '}
          {t('auth.register.terms_and')}{' '}
          <Link
            href={buildLocalizedPath('/privacy', currentLang)}
            className="underline hover:text-foreground"
          >
            {t('auth.register.privacy_link')}
          </Link>
        </p>
      </form>
    </Card>
  );
}
