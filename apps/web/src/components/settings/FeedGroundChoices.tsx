'use client';

/**
 * Settings › Feed › Card colours (ADR-422, owner 2026-12-14): the ground each kind's cards wear,
 * chosen kind by kind — none, or a light blue, green, red, orange, violet or yellow — and applied
 * to every card of the kind, those already in the feed included.
 *
 * A list per kind, its name beside it, on two columns from `sm` (owner: « juste une listbox […]
 * pour chaque rubrique », « sur 2 colonnes »),
 * whose items ARE the colours (owner: « pas de texte mais directement les couleurs »): each a
 * swatch drawn with the very classes the cards wear, « none » the card's own ground crossed out.
 * The colour's name stays, for assistive technologies alone. The application's own listbox
 * (`ui/select`), since a native `<option>` holds nothing but text; it says it is saving (`busy`)
 * and takes no second choice meanwhile.
 */
import { useId } from 'react';

import { FormSection } from '@/components/ui/form-section';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import type { FeedControl } from '@/hooks/useFeedPreferences';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { groundClasses } from '@/lib/feed/grounds';
import {
  FEED_GROUNDS,
  FEED_KINDS,
  type FeedGround,
  type FeedGrounds,
  type FeedKind,
} from '@/lib/feed/schemas';
import { Palette } from '@/lib/icons';
import { cn } from '@/lib/utils';

export interface FeedGroundChoicesProps {
  lng: Language;
  /** Each kind's ground, as the server completed it. */
  grounds: FeedGrounds;
  /** The control saving, if one is. */
  saving: FeedControl | null;
  onChoose: (kind: FeedKind, ground: FeedGround) => void;
}

/** « None » crossed out: a line from corner to corner over the card's own ground. */
const CROSSED =
  'bg-[linear-gradient(to_top_right,transparent_calc(50%-1px),var(--color-border)_50%,transparent_calc(50%+1px))]';

/** A colour as the list shows it: its swatch (a token's pill), its name for assistive technologies only. */
function Swatch({ ground, name }: { ground: FeedGround; name: string }) {
  return (
    <span className="inline-flex items-center">
      <span
        aria-hidden="true"
        data-ground={ground}
        className={cn(
          'block h-5 w-10 rounded-full border',
          groundClasses(ground),
          ground === 'none' && CROSSED
        )}
      />
      <span className="sr-only">{name}</span>
    </span>
  );
}

export function FeedGroundChoices({ lng, grounds, saving, onChoose }: FeedGroundChoicesProps) {
  const { t } = useTranslation(lng);
  const base = useId();
  return (
    <FormSection icon={Palette} title={t('feed.settings.grounds.label')}>
      <p className="mb-3 text-sm text-muted-foreground">{t('feed.settings.grounds.description')}</p>
      {/* One column on a phone, two from `sm` (owner, 2026-12-14). */}
      <ul className="grid gap-x-8 sm:grid-cols-2">
        {FEED_KINDS.map(kind => {
          const ground = grounds[kind] ?? 'none';
          const id = `${base}-${kind}`;
          return (
            <li
              key={kind}
              className="flex min-w-0 items-center justify-between gap-3 border-b py-2"
            >
              <label htmlFor={id} className="min-w-0 truncate text-sm">
                {t(`feed.kinds.${kind}`)}
              </label>
              <Select
                value={ground}
                busy={saving === `ground:${kind}`}
                onValueChange={value => {
                  const chosen = FEED_GROUNDS.find(each => each === value);
                  if (chosen && chosen !== ground) onChoose(kind, chosen);
                }}
              >
                <SelectTrigger id={id} className="w-24 shrink-0">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {FEED_GROUNDS.map(each => (
                    <SelectItem key={each} value={each}>
                      <Swatch ground={each} name={t(`feed.settings.grounds.options.${each}`)} />
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </li>
          );
        })}
      </ul>
    </FormSection>
  );
}
