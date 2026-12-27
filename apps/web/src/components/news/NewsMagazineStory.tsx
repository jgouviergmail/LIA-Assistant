'use client';

/**
 * One story of the News magazine, set by the role its composition gave it (owner, 2026-12-03).
 *
 * The feed's vocabulary — the title as the stretched way in, the read state, the marks, keep
 * and the publisher's page — set as a magazine sets it: what the article is filed under as a
 * kicker over its title, the title at its role's size, its standfirst, then its byline, the
 * source and the moment with the marks and the acts at the line's end. No edge, no shadow, no
 * ground: the sheet's rules part the stories.
 *
 * A story's visual stands where its role places it. It is the publisher's picture, or, when the
 * source declares none, a plate in the theme's tint holding the kicker and the title: the
 * article's own words, never the neutral cover. A story alone in its cell fills its row: its
 * visual grows from 3:2 with the height the row leaves, so that no column ends on a hole. A
 * story set beside its visual and without a picture is words alone, centred in its place.
 *
 * The type is the person's own font, shaped by size, weight, case and tracking (owner rule
 * 2026-11-24), and follows the sheet's width (`cqi`: the sheet is the container).
 */

import { useTranslation } from 'react-i18next';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import type { Language } from '@/i18n/settings';
import { newsCategoryKey } from '@/lib/news/categories';
import type { MagazineRole, MagazineStory } from '@/lib/news/magazine';
import { cn } from '@/lib/utils';
import type { NewsItem } from '@/types/news';
import {
  ArticleActions,
  ArticleMarks,
  ArticlePreview,
  ArticleTitle,
  useArticleWords,
} from './NewsArticleCard';
import { ArticleMeta } from './NewsArticleMeta';
import { NewsIllustration } from './NewsIllustration';

/** The title's size by role: one scale for the whole sheet, the lead's the largest. */
const TITLE: Readonly<Record<MagazineRole, string>> = {
  lead: 'text-[clamp(1.75rem,1.15rem+1.35cqi,2.625rem)] leading-[1.12] tracking-[-0.015em] line-clamp-4',
  feature:
    'text-[clamp(1.375rem,1rem+0.8cqi,1.875rem)] leading-[1.18] tracking-[-0.01em] line-clamp-4',
  column: 'text-[clamp(1.0625rem,0.9rem+0.35cqi,1.3125rem)] leading-snug line-clamp-4',
  side: 'text-[1.0625rem] leading-snug line-clamp-4',
  stack: 'text-[1.0625rem] leading-snug line-clamp-4',
  brief: 'text-base leading-snug line-clamp-3',
};
/** On a plate, a title takes the place of a picture: one step larger than beside one. */
const PLATE_TITLE: Readonly<Partial<Record<MagazineRole, string>>> = {
  lead: 'text-[clamp(2rem,1.25rem+1.8cqi,3.25rem)] leading-[1.08] tracking-[-0.02em] line-clamp-5',
  column:
    'text-[clamp(1.25rem,1rem+0.6cqi,1.625rem)] leading-[1.18] tracking-[-0.01em] line-clamp-5',
  side: 'text-[1.1875rem] leading-[1.2] line-clamp-5',
};

/** How much of its standfirst a role has room for; a stacked headline has none. */
const STANDFIRST: Readonly<Record<MagazineRole, string | null>> = {
  lead: 'text-[1.0625rem] line-clamp-4',
  feature: 'text-[0.9375rem] line-clamp-4',
  column: 'line-clamp-3',
  side: 'line-clamp-2',
  stack: null,
  brief: 'line-clamp-2',
};

/** The picture grows a little under the pointer, on the product's curve; never when asked not to. */
const ZOOM =
  '[&_img]:transition-[opacity,scale] [&_img]:duration-350 [&_img]:ease-in-out group-hover:[&_img]:scale-[1.03] motion-reduce:[&_img]:transition-none motion-reduce:group-hover:[&_img]:scale-100';

interface NewsMagazineStoryProps {
  story: MagazineStory;
  lng: Language;
  saveAllowed: boolean;
  /** Load its picture at once (the front). */
  eager: boolean;
  /** Alone in its cell: it fills its row, its visual taking the height left. */
  fill: boolean;
  onOpen?: (id: string) => void;
}

type Shared = Pick<NewsMagazineStoryProps, 'lng' | 'saveAllowed' | 'onOpen'>;

/** What the article is filed under, over its title; nothing for an article not judged. */
function Kicker({ item }: { item: NewsItem }) {
  const { t } = useTranslation();
  if (item.categories.length === 0) return null;
  return (
    <p
      data-news-kicker
      className="text-[0.6875rem] font-semibold uppercase leading-none tracking-[0.08em] text-primary"
    >
      {item.categories.map(category => t(newsCategoryKey(category))).join(' · ')}
    </p>
  );
}

/** Who published it and when, then its marks, then its acts at the line's end. */
function Byline({
  item,
  lng,
  saveAllowed,
  withLead,
}: Omit<Shared, 'onOpen'> & {
  item: NewsItem;
  /** Whether the story shows its standfirst: its marks speak of the words shown alone. */
  withLead: boolean;
}) {
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
      <ArticleMeta
        source={item.source_label}
        published={item.published_at}
        lng={lng}
        className="min-w-0 flex-1"
      />
      <ArticleMarks item={item} withLead={withLead} />
      <ArticleActions item={item} saveAllowed={saveAllowed} className="-mr-2 ml-auto" />
    </div>
  );
}

/** The kicker and the title, at the size of the place that holds them. */
function Head({
  story,
  onOpen,
  lng,
  plated,
}: Pick<Shared, 'lng' | 'onOpen'> & {
  story: MagazineStory;
  plated: boolean;
}) {
  const { item, role } = story;
  return (
    <>
      <Kicker item={item} />
      <ArticleTitle
        item={item}
        lng={lng}
        onOpen={onOpen}
        className={(plated && PLATE_TITLE[role]) || TITLE[role]}
      />
    </>
  );
}

/** The words under or beside a visual; without its head when a plate already holds it. */
function Words({
  story,
  lng,
  saveAllowed,
  onOpen,
  headed,
  className,
}: Shared & {
  story: MagazineStory;
  headed: boolean;
  className?: string;
}) {
  const { item, role } = story;
  const standfirst = STANDFIRST[role];
  return (
    <div className={cn('flex min-w-0 flex-col', role === 'lead' ? 'gap-3' : 'gap-2', className)}>
      {headed ? <Head story={story} lng={lng} onOpen={onOpen} plated={false} /> : null}
      {standfirst ? <ArticlePreview item={item} className={standfirst} /> : null}
      <Byline item={item} lng={lng} saveAllowed={saveAllowed} withLead={standfirst !== null} />
    </div>
  );
}

/** The plate: the title in the place of a picture the source does not have. */
function Plate({
  story,
  lng,
  onOpen,
  fill,
}: Pick<Shared, 'lng' | 'onOpen'> & {
  story: MagazineStory;
  fill: boolean;
}) {
  return (
    <div
      data-news-plate
      className={cn(
        'flex aspect-[3/2] w-full shrink-0 flex-col justify-end gap-2.5 rounded-lg border border-primary/20 bg-primary/10 p-5',
        fill && 'grow',
        story.role === 'lead' && 'gap-4 p-8'
      )}
    >
      <Head story={story} lng={lng} onOpen={onOpen} plated />
    </div>
  );
}

/**
 * The publisher's picture in its frame: 3:2 at the least (the frame's in-flow measure), growing
 * with what its place leaves; the picture fills the frame.
 */
function Picture({ item, eager, fill }: { item: NewsItem; eager: boolean; fill: boolean }) {
  return (
    <div data-news-frame className={cn('relative w-full shrink-0', fill && 'grow')}>
      <span aria-hidden="true" className="block aspect-[3/2] w-full" />
      <NewsIllustration
        reference={item.ref}
        available={item.has_image}
        eager={eager}
        className={cn('absolute inset-0 h-full w-full rounded-lg', ZOOM)}
      />
    </div>
  );
}

/** What a story holds: its visual where its role places one, then its words. */
function StoryBody({
  story,
  pictured,
  eager,
  fill,
  shared,
}: Pick<NewsMagazineStoryProps, 'story' | 'eager' | 'fill'> & {
  pictured: boolean;
  shared: Shared;
}) {
  const { item, visual } = story;
  if (visual === 'beside' && pictured) {
    return (
      <>
        {/* Beside its words, the picture takes the row's height, 3:2 at the least. */}
        <Picture item={item} eager={eager} fill={false} />
        <Words story={story} headed {...shared} className="self-center" />
      </>
    );
  }
  if (visual !== 'above') return <Words story={story} headed {...shared} />;
  return (
    <>
      {pictured ? (
        <Picture item={item} eager={eager} fill={fill} />
      ) : (
        <Plate story={story} lng={shared.lng} onOpen={shared.onOpen} fill={fill} />
      )}
      <Words story={story} headed={pictured} {...shared} />
    </>
  );
}

export function NewsMagazineStory({
  story,
  lng,
  saveAllowed,
  eager,
  fill,
  onOpen,
}: NewsMagazineStoryProps) {
  const { item, role, visual } = story;
  const { title } = useArticleWords(item);
  const pictured = visual !== null && item.has_image !== false;
  return (
    <article
      aria-label={title}
      data-news-role={role}
      {...focusKeyProps('news-story', item.id)}
      className={cn(
        'group relative min-w-0',
        visual === 'beside' && pictured && 'grid grid-cols-2 gap-x-8',
        visual === 'above' && 'flex flex-col gap-4',
        // Set beside a visual it does not have, a story is words centred in its place.
        visual === 'beside' && !pictured && 'flex flex-col justify-center',
        fill && 'flex-1'
      )}
    >
      <StoryBody
        story={story}
        pictured={pictured}
        eager={eager}
        fill={fill}
        shared={{ lng, saveAllowed, onOpen }}
      />
    </article>
  );
}
