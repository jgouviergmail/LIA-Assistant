'use client';

/**
 * « Keep »: an independent copy of an article in the person's library.
 *
 * One immutable save intent, shared by a card and the reader; a lost answer may be retried.
 * An icon on a card, where several stand side by side (named with what it does, filled once
 * kept); the same icon in the reader's bar. A copy already kept is said by the pressed state,
 * never by a second button: the control stays in place and refuses, it does not vanish with
 * the keyboard.
 */

import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Bookmark } from '@/lib/icons';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import { newsErrorKey } from '@/lib/news/errors';
import { cn } from '@/lib/utils';
import type { NewsContentRef } from '@/types/news';

export function NewsKeepAction({
  reference,
  savedId,
  allowed,
  title,
  onKept,
  className,
}: {
  reference: NewsContentRef;
  savedId: string | null;
  allowed: boolean;
  /** The article's title: several bookmarks stand side by side in a list. */
  title: string;
  onKept?: () => Promise<void>;
  className?: string;
}) {
  const { t } = useTranslation();
  const identity = JSON.stringify([reference, savedId]);
  const [acknowledged, setAcknowledged] = useState<{ identity: string; created: string | null }>({
    identity,
    created: null,
  });
  if (acknowledged.identity !== identity) {
    // A confirmed server transition supersedes the local acknowledgement without remounting focus.
    setAcknowledged({ identity, created: null });
  }
  const save = useNewsMutation<
    { article_id: string; revision_id: string },
    { id: string; origin_revision_id: string }
  >('POST');
  const saved =
    (acknowledged.identity === identity ? acknowledged.created : null) ??
    savedId ??
    reference.saved_id;
  const kept = Boolean(saved);
  const keep = async () => {
    if (!allowed || kept || !reference.article_id) return;
    const result = await save.run('/news/saved', {
      article_id: reference.article_id,
      revision_id: reference.revision_id,
    });
    if (!result?.value) return;
    setAcknowledged({ identity, created: result.value.id });
    await onKept?.().catch(() => {
      // The reading surface owns its refresh error, while this acknowledged copy remains kept.
    });
  };
  const failure = save.error;
  useEffect(() => {
    // An icon has no room for a sentence: a refusal is said once, as a notice.
    if (failure) toast.error(t(newsErrorKey(failure)));
  }, [failure, t]);
  const label = t(kept ? 'news.reader.kept_named' : 'news.reader.keep_named', { title });
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      aria-pressed={kept}
      aria-label={label}
      title={label}
      // Kept, or not allowed: it refuses in place (the guard is `keep`'s own).
      aria-disabled={!allowed || kept || undefined}
      isLoading={save.loading}
      onClick={() => void keep()}
      className={cn(kept && 'text-primary', className)}
    >
      <Bookmark className={cn(kept && 'fill-current')} aria-hidden="true" />
    </Button>
  );
}
