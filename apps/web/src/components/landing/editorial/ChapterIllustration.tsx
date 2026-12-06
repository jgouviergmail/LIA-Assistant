import illustrations from '../../../../public/landing/chapters/manifest.json';
import {
  CHAPTER_ILLUSTRATION_DEFAULT_WIDTH,
  CHAPTER_ILLUSTRATION_SIZE,
  chapterIllustrationLanguage,
  chapterIllustrationSrc,
  chapterIllustrationSrcSet,
  type ChapterIllustrationId,
} from '@/lib/landing/chapter-illustrations';
import { cn } from '@/lib/utils';

/** The SHA-256 the generator recorded for each master, by language then illustration. */
const REVISIONS: Readonly<Record<string, Readonly<Record<string, { sha256: string }>>>> =
  illustrations.sources;

/**
 * One of the landing's infographics, in the page's language (owner request 2026-12-05): a chapter's,
 * or « Beyond agents »'. A plain `<img>` on purpose (ADR-330): its candidates already exist as
 * files (`lib/landing/chapter-illustrations.ts`), each address carrying its master's revision, and
 * it claims the masters' size before any arrives, so nothing moves under the reader.
 */
export function ChapterIllustration({
  id,
  lng,
  alt,
  sizes,
  className,
}: {
  id: ChapterIllustrationId;
  /** The page's language: the words drawn in the picture are in it. */
  lng: string;
  /** Says what the picture shows, translated by the caller. */
  alt: string;
  /** The `sizes` of the place drawing it — one of the module's constants. */
  sizes: string;
  className?: string;
}) {
  const language = chapterIllustrationLanguage(lng);
  // The guard holds every illustration of every language to a recorded master.
  const sha256 = REVISIONS[language]?.[id]?.sha256 ?? '';
  return (
    // eslint-disable-next-line @next/next/no-img-element -- pre-generated static variants, no optimizer (ADR-330)
    <img
      src={chapterIllustrationSrc(id, language, CHAPTER_ILLUSTRATION_DEFAULT_WIDTH, sha256)}
      srcSet={chapterIllustrationSrcSet(id, language, sha256)}
      sizes={sizes}
      width={CHAPTER_ILLUSTRATION_SIZE.width}
      height={CHAPTER_ILLUSTRATION_SIZE.height}
      alt={alt}
      loading="lazy"
      decoding="async"
      className={cn(
        'h-auto w-full rounded-2xl border border-border shadow-[var(--lia-shadow-sm)]',
        className
      )}
    />
  );
}
