'use client';

import dynamic from 'next/dynamic';
import { useRef, useState } from 'react';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useApiMutation } from '@/hooks/useApiMutation';
import { WRITING_API, WRITING_PRIVATE, writingFileUrl } from '@/hooks/useWriting';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { generateUUID } from '@/lib/utils';
import { formatDate } from '@/lib/format';
import { needsWordReview } from '@/lib/writing/availability';
import type { WritingHistoryPage, WritingRevision, WritingSnapshot } from '@/types/writing';
import { Button } from '@/components/ui/button';
import { Pagination } from '@/components/ui/pagination';
import { Skeleton } from '@/components/ui/skeleton';
import { Added, Removed, WritingComparison } from './WritingComparison';

// The Word engine, loaded with the first Word version opened in the history.
const NativeWordVersion = dynamic(() => import('./NativeWordVersion'), { ssr: false });

interface Restore {
  command_id: string;
  expected_revision: number;
  source_revision: number;
}

/**
 * How many versions stay on hand: the ones a walk through neighbouring rows reads twice. A
 * Word version is held with its whole package, so fewer of them are kept.
 */
const KEPT_VERSIONS = { words: 8, pages: 3 } as const;

/**
 * How many opened versions stay laid out, hidden, while another one is read: going back to one
 * of them shows it at once, its page already open and its changes already marked (a Word page
 * takes seconds to open and mark, measured 2026-12-04: 5.7 s to 15 s on a long document).
 */
const KEPT_VIEWS = 3;

/** An opened version, with what its reading needs: kept while it is among the last opened. */
interface OpenedVersion {
  revision: WritingRevision;
  base: WritingSnapshot;
  before?: WritingSnapshot;
}

/**
 * The versions already read, by their own number: a saved version never changes, so the one
 * read as « before » of a row is not asked again when its own row opens. A version is filed
 * under the number it carries, never under the one that was asked.
 */
function useVersions(kept: number) {
  const [versions, setVersions] = useState<ReadonlyMap<number, WritingSnapshot>>(new Map());
  const keep = (snapshot: WritingSnapshot) =>
    setVersions(known => {
      if (known.has(snapshot.document.revision)) return known;
      const next = new Map(known).set(snapshot.document.revision, snapshot);
      // The oldest read leaves first: the map keeps the order its entries came in.
      for (const number of next.keys()) {
        if (next.size <= kept) break;
        next.delete(number);
      }
      return next;
    });
  return { versions, keep };
}

/**
 * The selected version and the one before it, each read once. A Word version is read with its
 * package, to be shown on its page as the editor shows the document; a text is read as its
 * words alone, which is all its comparison shows.
 */
function useVersionPair(endpoint: string, number: number | null, paged: boolean) {
  const representation = paged ? 'native' : 'text';
  const { versions, keep } = useVersions(paged ? KEPT_VERSIONS.pages : KEPT_VERSIONS.words);
  const previousNumber = number !== null && number > 1 ? number - 1 : null;
  const source = useApiQuery<WritingSnapshot>(endpoint, {
    componentName: 'WritingHistorySnapshot',
    params: { revision: number ?? undefined, representation },
    enabled: number !== null && !versions.has(number),
    config: WRITING_PRIVATE,
    onSuccess: keep,
  });
  const previous = useApiQuery<WritingSnapshot>(endpoint, {
    componentName: 'WritingHistoryPrevious',
    params: { revision: previousNumber ?? undefined, representation },
    enabled: previousNumber !== null && !versions.has(previousNumber),
    config: WRITING_PRIVATE,
    onSuccess: keep,
  });
  return {
    base: number === null ? undefined : versions.get(number),
    before: previousNumber === null ? undefined : versions.get(previousNumber),
    /** The version has none before it: it is shown as it is. */
    first: previousNumber === null,
    loading: source.loading || previous.loading,
    failed: source.error !== null || previous.error !== null,
  };
}

export function WritingHistory({
  lng,
  head,
  ready,
  onApply,
  onBusy,
}: {
  lng: Language;
  head: WritingSnapshot;
  ready: boolean;
  onApply: (snapshot: WritingSnapshot) => void;
  onBusy: (busy: boolean) => void;
}) {
  const { t } = useTranslation(lng);
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<WritingRevision | null>(null);
  const [failed, setFailed] = useState(false);
  const pending = useRef<Restore | null>(null);
  const endpoint = `${WRITING_API}/${head.document.id}`;
  const [pageSize, setPageSize] = useState(1);
  const history = useApiQuery<WritingHistoryPage>(`${endpoint}/history`, {
    componentName: 'WritingHistory',
    params: { offset: (page - 1) * pageSize },
    config: WRITING_PRIVATE,
    refreshOn: [head.document.revision],
    onSuccess: data => setPageSize(data.page_size),
  });
  const pair = useVersionPair(endpoint, selected?.number ?? null, head.document.format === 'docx');
  const { base, before } = pair;
  // The last versions opened stay laid out: the one read now first.
  const [opened, setOpened] = useState<readonly OpenedVersion[]>([]);
  if (
    selected !== null &&
    base !== undefined &&
    (pair.first || before !== undefined) &&
    opened[0]?.revision.number !== selected.number
  )
    setOpened(previous =>
      [
        { revision: selected, base, before },
        ...previous.filter(item => item.revision.number !== selected.number),
      ].slice(0, KEPT_VIEWS)
    );
  const restore = useApiMutation<Restore, WritingSnapshot>({
    method: 'POST',
    componentName: 'WritingRestore',
    config: WRITING_PRIVATE,
    retainResponse: false,
  });

  const restoreSelected = async () => {
    if (!ready || !base || restore.loading) return;
    const target = base.document.revision;
    const revision = head.document.revision;
    const last = pending.current;
    const body =
      last?.source_revision === target && last.expected_revision === revision
        ? last
        : { command_id: generateUUID(), expected_revision: revision, source_revision: target };
    pending.current = body;
    setFailed(false);
    onBusy(true);
    try {
      const saved = await restore.mutate(`${endpoint}/restore`, body);
      if (saved) {
        pending.current = null;
        onApply(saved);
      }
    } catch {
      setFailed(true);
    } finally {
      onBusy(false);
    }
  };

  return (
    <div
      className="space-y-4 rounded-surface border bg-card p-3 sm:p-5"
      aria-busy={history.loading}
    >
      {history.loading && !history.data && <Skeleton className="h-28" />}
      {history.error && <p role="alert">{t('writing.loadError')}</p>}
      {history.data && (
        <ul className="divide-y">
          {history.data.revisions.map(revision => {
            const current = selected?.number === revision.number;
            const view = opened.find(item => item.revision.number === revision.number);
            return (
              <li key={revision.number}>
                <Button
                  className="h-auto min-h-11 w-full flex-wrap justify-start text-start whitespace-normal"
                  variant="ghost"
                  aria-current={current}
                  aria-expanded={current}
                  onClick={() => {
                    if (restore.loading) return;
                    setFailed(false);
                    setSelected(current ? null : revision);
                  }}
                >
                  <span>
                    {t('writing.version', { number: revision.number })} ·{' '}
                    {t(`writing.revisionKind.${revision.kind}`)}
                  </span>
                  <time
                    dateTime={revision.created_at}
                    className="ms-auto text-end text-xs font-normal tabular-nums text-muted-foreground"
                  >
                    {formatDate(revision.created_at, lng, {
                      dateStyle: 'short',
                      timeStyle: 'short',
                    })}
                  </time>
                </Button>
                {current && !view && (
                  <div className="pb-4" aria-busy={pair.loading}>
                    {pair.failed ? (
                      <p role="alert">{t('writing.loadError')}</p>
                    ) : (
                      <Skeleton className="h-28" />
                    )}
                  </div>
                )}
                {view && (
                  // Kept laid out while another version is read: back on it, it shows at once.
                  <div className="pb-4" hidden={!current}>
                    <RevisionComparison
                      lng={lng}
                      base={view.base}
                      head={head}
                      before={view.before}
                      reviewed={revision.kind === 'review'}
                      ready={ready}
                      loading={current && restore.loading}
                      failed={current && failed}
                      onRestore={() => void restoreSelected()}
                    />
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {history.data && history.data.total > pageSize && (
        <Pagination
          currentPage={page}
          totalPages={Math.ceil(history.data.total / pageSize)}
          onPageChange={next => {
            if (restore.loading) return;
            setSelected(null);
            // The rows of another page are not this page's: none is opened again unseen.
            setOpened([]);
            setPage(next);
          }}
        />
      )}
    </div>
  );
}

function RevisionComparison({
  lng,
  base,
  before,
  head,
  reviewed,
  ready,
  loading,
  failed,
  onRestore,
}: {
  lng: Language;
  base: WritingSnapshot;
  before?: WritingSnapshot;
  head: WritingSnapshot;
  reviewed: boolean;
  ready: boolean;
  loading: boolean;
  failed: boolean;
  onRestore: () => void;
}) {
  const { t } = useTranslation(lng);
  const { id, revision, format } = base.document;
  const details = before && <RevisionDetails lng={lng} snapshot={base} previous={before} />;
  const saved = base.native_editor?.file_base64;
  return (
    <div className="space-y-3">
      {format !== 'docx' ? (
        <WritingComparison
          before={before ? before.text : null}
          after={base.text}
          lng={lng}
          details={details}
        />
      ) : saved === undefined ? (
        // A Word version is read on its page alone (owner request 2026-12-04): never told in
        // its words instead.
        <p role="alert" className="rounded-lg border border-destructive/40 p-3 text-sm">
          {t('writing.versionPage.missing')}
        </p>
      ) : (
        <>
          <NativeWordVersion
            key={revision}
            lng={lng}
            number={revision}
            saved={saved}
            // The first version has none before it (null); one whose package cannot be read
            // leaves the page shown as it is (undefined).
            before={before === undefined ? null : before.native_editor?.file_base64}
          />
          {details}
        </>
      )}
      <div className="flex flex-wrap gap-2">
        <Button asChild variant="outline">
          <a download href={writingFileUrl(id, revision)}>
            {t(needsWordReview(base) ? 'writing.downloadWithWordMarks' : 'writing.download')}
          </a>
        </Button>
        {reviewed && format === 'docx' && (
          <Button asChild variant="outline">
            <a download href={writingFileUrl(id, revision, false, true)}>
              {t('writing.trackedDownload')}
            </a>
          </Button>
        )}
        {/* Never `disabled`: the restore it starts would take the focus away from it. */}
        <Button
          onClick={() => {
            if (ready && revision !== head.document.revision) onRestore();
          }}
          aria-disabled={!ready || revision === head.document.revision || undefined}
          isLoading={loading}
        >
          {t('writing.restore')}
        </Button>
      </div>
      {failed && <p role="alert">{t('writing.changeError')}</p>}
    </div>
  );
}

/**
 * What a version changed besides its words: its title, its protected passages. A Word
 * version's formatting is marked on its page.
 */
function RevisionDetails({
  lng,
  snapshot,
  previous,
}: {
  lng: Language;
  snapshot: WritingSnapshot;
  previous: WritingSnapshot;
}) {
  const { t } = useTranslation(lng);
  const titleChanged = snapshot.document.title !== previous.document.title;
  const phrases = snapshot.protected_phrases ?? [];
  const formerPhrases = previous.protected_phrases ?? [];
  const protectedChanged = JSON.stringify(phrases) !== JSON.stringify(formerPhrases);
  if (!titleChanged && !protectedChanged) return null;
  return (
    <div className="space-y-2 border-t pt-3 text-sm">
      {titleChanged && (
        <p>
          <strong>{t('writing.documentTitle')}: </strong>
          <Removed className="me-1">{previous.document.title}</Removed>
          <Added>{snapshot.document.title}</Added>
        </p>
      )}
      {protectedChanged && (
        <div>
          <strong>{t('writing.protectionChanged')}</strong>
          <ul>
            {phrases.map(phrase => (
              <li key={phrase}>
                {formerPhrases.includes(phrase) ? phrase : <Added>{phrase}</Added>}
              </li>
            ))}
            {formerPhrases
              .filter(phrase => !phrases.includes(phrase))
              .map(phrase => (
                <li key={phrase}>
                  <Removed>{phrase}</Removed>
                </li>
              ))}
          </ul>
        </div>
      )}
    </div>
  );
}
