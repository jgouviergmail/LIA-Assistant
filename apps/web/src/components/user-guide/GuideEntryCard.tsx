/**
 * The door to the user guide in the help page, between « How LIA works » and the
 * questions.
 *
 * Drawn on the server and handed to the page as a slot: the help page's browser
 * bundle learns nothing of the guide.
 */

import Link from 'next/link';

import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { ArrowRight, BookOpen, Footprints } from '@/lib/icons';
import { GUIDE_GROUPS } from '@/lib/user-guide/chapters';
import { GUIDE_FIRST_STEPS_ANCHOR, guideGroupAnchor, guideHomeHref } from '@/lib/user-guide/links';
import { GUIDE_GROUP_ICONS } from '@/lib/user-guide/visuals';

const TILE =
  'flex h-full items-start gap-3 rounded-lg border border-border bg-background p-3.5 transition-colors hover:border-primary/60 hover:bg-accent/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

export function GuideEntryCard({ lng, t }: { lng: Language; t: TextTranslator }) {
  const tiles = [
    {
      href: guideHomeHref(lng, GUIDE_FIRST_STEPS_ANCHOR),
      icon: Footprints,
      title: t('user_guide.first_steps.title'),
      text: t('user_guide.entry.first_steps'),
    },
    ...GUIDE_GROUPS.map(group => ({
      href: guideHomeHref(lng, guideGroupAnchor(group)),
      icon: GUIDE_GROUP_ICONS[group],
      title: t(`user_guide.groups.${group}.title`),
      text: t(`user_guide.groups.${group}.text`),
    })),
  ];
  return (
    <Card className="p-6">
      <div className="flex items-start gap-3">
        <div className="rounded-lg bg-gradient-to-br from-primary/20 to-primary/10 p-2">
          <BookOpen aria-hidden="true" className="h-5 w-5 text-primary" />
        </div>
        <div className="min-w-0">
          <h2 className="text-xl font-semibold">{t('user_guide.title')}</h2>
          <p className="text-sm text-muted-foreground">{t('user_guide.subtitle')}</p>
          {/* Under the words, never at the far end of the row: the companion stands there. */}
          <Button asChild className="mt-4">
            <Link href={guideHomeHref(lng)}>
              {t('user_guide.entry.open')}
              <ArrowRight aria-hidden="true" />
            </Link>
          </Button>
        </div>
      </div>
      <ul className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {tiles.map(({ href, icon: Icon, title, text }) => (
          <li key={href} className="min-w-0">
            <Link href={href} className={TILE}>
              <Icon aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
              <span className="min-w-0">
                <span className="block text-sm font-semibold">{title}</span>
                <span className="mt-0.5 block text-xs leading-relaxed text-muted-foreground">
                  {text}
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}
