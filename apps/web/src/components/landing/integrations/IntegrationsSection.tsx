import type { CSSProperties } from 'react';
import { Plug, Puzzle, Smartphone, type LucideIcon } from '@/lib/icons';
import { initI18next } from '@/i18n';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { LIA_MARK_SRC } from '@/lib/brand';
import { cn } from '@/lib/utils';
import { AnimatedCounter } from '../AnimatedCounter';
import { FadeInOnScroll } from '../FadeInOnScroll';
import { LANDING_STATS } from '../constants';
import {
  COMPOSIO_MARK,
  CONSTELLATION_RINGS,
  INTEGRATION_FAMILY_IDS,
  INTEGRATION_STANDARDS,
  chipPlacements,
  serviceName,
  servicesOf,
  type IntegrationFamilyId,
} from './integrations-data';
import styles from './IntegrationsConstellation.module.css';

const INTEGRATIONS = 'landing.integrations';

/** The glyph of a family drawn by LIA; Composio's card wears Composio's own mark. */
const FAMILY_ICONS: Readonly<Record<Exclude<IntegrationFamilyId, 'composio'>, LucideIcon>> = {
  native: Plug,
  mcp: Puzzle,
};

/**
 * The services LIA reaches (owner request 2026-12-13: the best-known services LIA works with,
 * directly through its connectors or through Composio, Composio named): a constellation of their
 * marks around LIA's, then one card per family — native connectors, the open MCP standard,
 * Composio's catalogue — each listing its services by name, the way back from a person's own
 * devices (ADR-420), the open standards spoken, and what the marks are.
 *
 * The constellation is a picture for the eye (`aria-hidden`): every service it draws is named in
 * its family's card, so a screen reader reads the lists, never the picture. Server-rendered; the
 * motion is the stylesheet's alone, held still by the cosmos switches (reduced motion, the
 * visitor's pause). The one figure the section quotes is a floor of Composio's catalogue
 * (`LANDING_STATS.composioApps`).
 */
export async function IntegrationsSection({ lng }: { lng: string }) {
  const { t } = await initI18next(lng);
  const language = lng as Language;
  const placements = chipPlacements();

  return (
    <section
      id="integrations"
      aria-labelledby="integrations-title"
      className="landing-section scroll-mt-24 py-12 sm:py-20"
    >
      <div className="mx-auto max-w-6xl gutter-page">
        <FadeInOnScroll>
          {/* Centred, as every big title of the page and its subtitle (owner, 2026-12-05). */}
          <div className="text-center">
            <h2
              id="integrations-title"
              className="text-3xl font-bold tracking-tight mobile:text-4xl"
            >
              {t(`${INTEGRATIONS}.title`)}
            </h2>
            <p className="mt-4 leading-7 text-muted-foreground">{t(`${INTEGRATIONS}.sub`)}</p>
          </div>

          <figure aria-hidden="true" className="mt-8">
            <div className={styles.stage}>
              <div className={styles.halo} />
              {CONSTELLATION_RINGS.map(ring => (
                <span
                  key={ring.family}
                  className={styles.ring}
                  style={
                    {
                      '--d': ring.diameter,
                      '--t': `${ring.period}s`,
                      '--trail': ring.glow,
                    } as CSSProperties
                  }
                >
                  <span className={styles.trail} />
                </span>
              ))}
              <span className={styles.core}>
                {/* eslint-disable-next-line @next/next/no-img-element -- LIA's static mark of public/, no optimizer */}
                <img
                  src={LIA_MARK_SRC}
                  alt=""
                  width={64}
                  height={64}
                  loading="lazy"
                  decoding="async"
                />
              </span>
              {placements.map(({ service, x, y, ring, delay }) => (
                <span
                  key={service.id}
                  className={styles.chip}
                  style={
                    {
                      left: `${x}%`,
                      top: `${y}%`,
                      '--s': ring.chip,
                      '--delay': `${delay}s`,
                    } as CSSProperties
                  }
                >
                  {/* eslint-disable-next-line @next/next/no-img-element -- a static mark of public/, no optimizer */}
                  <img
                    src={service.mark}
                    alt=""
                    width={32}
                    height={32}
                    loading="lazy"
                    decoding="async"
                  />
                </span>
              ))}
            </div>
            <ul className={styles.legend}>
              {CONSTELLATION_RINGS.map(ring => (
                <li key={ring.family}>
                  <span className={styles.dot} style={{ '--dot': ring.glow } as CSSProperties} />
                  {t(`${INTEGRATIONS}.${ring.family}.legend`)}
                </li>
              ))}
            </ul>
          </figure>

          <div className="mt-10 grid gap-4 lg:grid-cols-3">
            {INTEGRATION_FAMILY_IDS.map(family => (
              <FamilyCard key={family} family={family} language={language} t={t} />
            ))}
          </div>

          <div className="mt-4 grid gap-4 md:grid-cols-[minmax(0,1fr)_auto] md:items-center">
            <div className="flex items-start gap-3 rounded-2xl border border-border bg-background/80 p-5 sm:p-6">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-full border border-primary/25 bg-primary/10">
                <Smartphone className="size-5 text-primary" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <h3 className="font-semibold">{t(`${INTEGRATIONS}.devices.title`)}</h3>
                <p className="mt-1 text-sm leading-6 text-muted-foreground">
                  {t(`${INTEGRATIONS}.devices.body`)}
                </p>
              </div>
            </div>
            <div className="text-center md:text-left">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                {t(`${INTEGRATIONS}.standards_label`)}
              </p>
              <ul className="mt-2 flex flex-wrap justify-center gap-2 md:justify-start">
                {INTEGRATION_STANDARDS.map(standard => (
                  <li
                    key={standard}
                    className="rounded-full border border-border bg-background/80 px-3 py-1 text-xs font-semibold"
                  >
                    {standard}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <p className="mt-6 text-center text-xs leading-5 text-muted-foreground">
            {t(`${INTEGRATIONS}.note`)}
          </p>
        </FadeInOnScroll>
      </div>
    </section>
  );
}

/** One family: its title, what it does for the person, and the names of its services. */
function FamilyCard({
  family,
  language,
  t,
}: {
  family: IntegrationFamilyId;
  language: Language;
  t: TextTranslator;
}) {
  const title = t(`${INTEGRATIONS}.${family}.title`);
  const composio = family === 'composio';
  const Icon = composio ? null : FAMILY_ICONS[family];
  return (
    <article
      className={cn(
        'flex flex-col rounded-2xl border p-5 sm:p-6',
        composio
          ? 'border-primary/40 bg-[color-mix(in_srgb,var(--color-primary)_7%,var(--color-background))]'
          : 'border-border bg-background/80'
      )}
    >
      <div className="flex items-center gap-3">
        <span
          className={cn(
            'flex size-10 shrink-0 items-center justify-center rounded-full border',
            composio ? 'border-border bg-white' : 'border-primary/25 bg-primary/10'
          )}
        >
          {Icon ? (
            <Icon className="size-5 text-primary" aria-hidden="true" />
          ) : (
            // eslint-disable-next-line @next/next/no-img-element -- Composio's own mark of public/, no optimizer
            <img
              src={COMPOSIO_MARK}
              alt=""
              width={20}
              height={20}
              loading="lazy"
              decoding="async"
              className="size-5"
            />
          )}
        </span>
        <h3 className="min-w-0 break-words text-lg font-semibold">{title}</h3>
      </div>
      {composio && (
        <p className="mt-4 flex flex-wrap items-baseline gap-x-2">
          <span className="bg-clip-text text-4xl font-extrabold leading-none tracking-tight text-transparent [background-image:var(--cosmos-grad)]">
            <AnimatedCounter target={LANDING_STATS.composioApps} suffix="+" locale={language} />
          </span>
          <span className="text-sm font-medium text-muted-foreground">
            {t(`${INTEGRATIONS}.composio.stat_label`)}
          </span>
        </p>
      )}
      <p className="mt-3 text-sm leading-6 text-muted-foreground">
        {t(`${INTEGRATIONS}.${family}.body`)}
      </p>
      {/* The list follows the words: a short card ends under its list rather than leaving a gap
          above it (its services are content, not a foot to line up). */}
      <div className="pt-4">
        <ul
          aria-label={t(`${INTEGRATIONS}.list_label`, { family: title })}
          className="flex flex-wrap gap-2 border-t border-border pt-4"
        >
          {servicesOf(family).map(service => (
            <li
              key={service.id}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background/80 py-1 pl-1 pr-2 text-xs font-medium"
            >
              <span className="flex size-5 shrink-0 items-center justify-center rounded-md bg-white">
                {/* eslint-disable-next-line @next/next/no-img-element -- a static mark of public/, no optimizer */}
                <img
                  src={service.mark}
                  alt=""
                  width={14}
                  height={14}
                  loading="lazy"
                  decoding="async"
                  className="size-3.5 object-contain"
                />
              </span>
              {serviceName(service, language)}
            </li>
          ))}
        </ul>
      </div>
    </article>
  );
}
