/**
 * A document row (ADR-259): a named checkbox, and its actions ONE way
 * (ADR-208) — download as a link, move (uploads only), delete red at rest.
 * Names are asserted by key in the global stub and in English and French
 * through the real locales, as the frontend contract requires.
 */

import i18next from 'i18next';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import en from '@/../locales/en/translation.json';
import fr from '@/../locales/fr/translation.json';
import type { RAGDocument } from '@/types/rag-spaces';

import { DocumentRow } from '../DocumentRow';

function document(over: Partial<RAGDocument> = {}): RAGDocument {
  return {
    id: 'd1',
    original_filename: 'report.pdf',
    file_size: 2048,
    content_type: 'application/pdf',
    status: 'ready',
    error_message: null,
    error_code: null,
    chunk_count: 3,
    embedding_model: 'm',
    embedding_tokens: 0,
    embedding_cost_eur: 0,
    source_type: 'upload',
    drive_file_id: null,
    created_at: '2026-09-02T10:00:00Z',
    ...over,
  };
}

function render(over: Partial<React.ComponentProps<typeof DocumentRow>> = {}) {
  const handlers = { onToggle: vi.fn(), onDelete: vi.fn(), onMove: vi.fn() };
  const utils = renderWithProviders(
    <DocumentRow
      document={document()}
      selected={false}
      downloadHref="https://api.test/rag-spaces/s1/documents/d1/download"
      deleting={false}
      {...handlers}
      {...over}
    />
  );
  return { ...utils, ...handlers };
}

describe('DocumentRow', () => {
  it("explains a coded failure in the person's language, remedy included", () => {
    render({
      document: document({
        status: 'error',
        error_code: 'scanned_pdf_no_text_layer',
        error_message: 'No text content extracted',
      }),
    });
    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(
      within(row).getByText('spaces.documents.errors.scanned_pdf_no_text_layer')
    ).toBeInTheDocument();
    // Written before LIA read scans (2026-11-26): the sentence names the remedy
    // now that a scan is read — add the file again.
    expect(en.spaces.documents.errors.scanned_pdf_no_text_layer).toBe(
      'This scanned PDF was added before LIA could read scanned pages. Add it again to have it read.'
    );
    expect(fr.spaces.documents.errors.scanned_pdf_no_text_layer).toBe(
      'Ce PDF scanné a été ajouté avant que LIA sache lire les pages scannées. Ajoute-le de nouveau pour qu\u2019il soit lu.'
    );
  });

  it.each(['ocr_disabled', 'ocr_too_many_pages', 'ocr_unreadable'])(
    'explains why the pictures of a document were not read (%s)',
    code => {
      render({
        document: document({ status: 'error', error_code: code, error_message: 'technical' }),
      });
      const row = screen.getByRole('listitem', { name: 'report.pdf' });
      expect(within(row).getByText(`spaces.documents.errors.${code}`)).toBeInTheDocument();
    }
  );

  it('keeps a failure without a code as the badge title alone', () => {
    render({
      document: document({
        status: 'error',
        error_code: null,
        error_message: 'Text extraction failed: boom',
      }),
    });
    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(within(row).getByTitle('Text extraction failed: boom')).toBeInTheDocument();
    expect(within(row).queryByText(/^spaces\.documents\.errors\./)).not.toBeInTheDocument();
  });

  it('falls back to the message when the code is unknown to this build', () => {
    render({
      document: document({
        status: 'error',
        error_code: 'a_code_from_a_newer_server',
        error_message: 'Something new',
      }),
    });
    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(within(row).getByTitle('Something new')).toBeInTheDocument();
    expect(within(row).queryByText(/^spaces\.documents\.errors\./)).not.toBeInTheDocument();
  });

  it('offers a named checkbox that toggles the selection', async () => {
    const { user, onToggle } = render();
    const box = screen.getByRole('checkbox', { name: 'spaces.documents.select_row' });
    expect(box).not.toBeChecked();
    await user.click(box);
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it('downloads through a link, moves and deletes through named actions', async () => {
    const { user, onMove, onDelete } = render();
    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(within(row).getByRole('link', { name: 'spaces.documents.download' })).toHaveAttribute(
      'href',
      'https://api.test/rag-spaces/s1/documents/d1/download'
    );
    await user.click(within(row).getByRole('button', { name: 'spaces.documents.move' }));
    expect(onMove).toHaveBeenCalledWith('d1');
    await user.click(within(row).getByRole('button', { name: 'common.delete' }));
    expect(onDelete).toHaveBeenCalledWith('d1');
  });

  it('opens a copy in Rédaction from its own action, left of the download', async () => {
    const onOpen = vi.fn();
    const { user } = render({
      document: document({ original_filename: 'notes.md' }),
      writing: { onOpen, busy: false },
    });
    const row = screen.getByRole('listitem', { name: 'notes.md' });
    const writing = within(row).getByRole('button', { name: 'writing.openInWriting' });
    const download = within(row).getByRole('link', { name: 'spaces.documents.download' });
    // Left of the download, so before it in the reading order.
    expect(writing.compareDocumentPosition(download) & Node.DOCUMENT_POSITION_FOLLOWING).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING
    );
    await user.click(writing);
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it('says on its own action that the copy is being opened, and takes no second press', async () => {
    const onOpen = vi.fn();
    const { user } = render({
      document: document({ original_filename: 'notes.md' }),
      writing: { onOpen, busy: true },
    });
    const writing = screen.getByRole('button', { name: 'writing.openInWriting' });
    expect(writing).toHaveAttribute('aria-busy', 'true');
    await user.click(writing);
    expect(onOpen).not.toHaveBeenCalled();
  });

  it('offers no Rédaction where its caller offers none, nor on a lost original', () => {
    render({ document: document({ original_filename: 'notes.md' }) });
    expect(screen.queryByRole('button', { name: 'writing.openInWriting' })).not.toBeInTheDocument();
  });

  it('opens nothing in Rédaction from a lost original', () => {
    render({
      document: document({ original_filename: 'notes.md', original_available: false }),
      writing: { onOpen: vi.fn(), busy: false },
    });
    expect(screen.queryByRole('button', { name: 'writing.openInWriting' })).not.toBeInTheDocument();
  });

  it('names the Rédaction action in English and in French', () => {
    expect(en.writing.openInWriting).toBe('Open in Writing');
    expect(fr.writing.openInWriting).toBe('Ouvrir dans Rédaction');
  });

  it('offers no move on a row another system manages', () => {
    render({ document: document({ source_type: 'drive', drive_file_id: 'f1' }) });
    expect(screen.queryByRole('button', { name: 'spaces.documents.move' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'spaces.documents.download' })).toBeInTheDocument();
  });

  it('offers neither move nor delete on a kept answer, and says what it is', () => {
    // The bookmark is the record; its projection goes with the bookmark.
    render({ document: document({ source_type: 'bookmark', original_filename: 'Kept.md' }) });
    const row = screen.getByRole('listitem', { name: 'Kept.md' });
    expect(within(row).getByText('spaces.bookmarks.source_type_bookmark')).toBeInTheDocument();
    expect(
      within(row).queryByRole('button', { name: 'spaces.documents.move' })
    ).not.toBeInTheDocument();
    expect(within(row).queryByRole('button', { name: 'common.delete' })).not.toBeInTheDocument();
    expect(
      within(row).getByRole('link', { name: 'spaces.documents.download' })
    ).toBeInTheDocument();
  });

  it('names the kept-answer badge and the skip reasons in English and in French', () => {
    expect(en.spaces.bookmarks.source_type_bookmark).toBe('Kept answer');
    expect(fr.spaces.bookmarks.source_type_bookmark).toBe('Réponse conservée');
    expect(en.spaces.documents.skip.document_managed_by_bookmarks).toBe('a kept answer');
    expect(fr.spaces.documents.skip.document_managed_by_bookmarks).toBe('une réponse conservée');
    expect(en.spaces.documents.skip.document_managed_by_mail).toBe(
      'kept in sync from a Gmail label'
    );
  });

  it('says an original that is gone, and offers no download that could only fail', async () => {
    // ADR-395: the passages still serve the search; the file is no longer stored.
    const { user, onDelete } = render({ document: document({ original_available: false }) });
    const row = screen.getByRole('listitem', { name: 'report.pdf' });

    expect(within(row).getByText('spaces.documents.original_missing')).toBeInTheDocument();
    expect(within(row).getByText('spaces.documents.original_missing_hint')).toBeInTheDocument();
    expect(
      within(row).queryByRole('link', { name: 'spaces.documents.download' })
    ).not.toBeInTheDocument();
    // What does not need the file stays possible.
    await user.click(within(row).getByRole('button', { name: 'common.delete' }));
    expect(onDelete).toHaveBeenCalledWith('d1');
  });

  it('keeps the download when the answer did not look (no fact, no claim)', () => {
    render({ document: document({ original_available: null }) });
    expect(screen.getByRole('link', { name: 'spaces.documents.download' })).toBeInTheDocument();
    expect(screen.queryByText('spaces.documents.original_missing')).not.toBeInTheDocument();
  });

  it('says a lost original once when the indexing already named it', () => {
    render({
      document: document({
        status: 'error',
        error_code: 'file_missing',
        error_message: 'File not found on disk',
        original_available: false,
      }),
    });
    expect(screen.getByText('spaces.documents.errors.file_missing')).toBeInTheDocument();
    expect(screen.queryByText('spaces.documents.original_missing_hint')).not.toBeInTheDocument();
  });

  it('names a lost original in English and in French', () => {
    expect(en.spaces.documents.original_missing).toBe('Original lost');
    expect(fr.spaces.documents.original_missing).toBe('Original perdu');
    expect(fr.chat.knowledge_picker.file_missing).toContain('{{name}}');
  });

  it('names its actions in English and in French', () => {
    const enDocs = en.spaces.documents;
    const frDocs = fr.spaces.documents;
    expect(enDocs.download).toBe('Download');
    expect(frDocs.download).toBe('Télécharger');
    expect(enDocs.move).toBe('Move to another space…');
    expect(frDocs.move).toBe('Déplacer vers un autre espace…');
    expect(enDocs.row_actions).toContain('{{name}}');
    expect(frDocs.row_actions).toContain('{{name}}');
  });

  it("writes its facts in the app's language, never the browser's", () => {
    render({
      document: document({
        file_size: 412_000,
        embedding_tokens: 1000,
        embedding_cost_eur: 0.0001,
      }),
    });
    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    // The stub reads French: French units and decimals, a French date — the
    // test environment's own locale (en-US) would have written « 9/2/2026 ».
    const facts = row.textContent ?? '';
    expect(facts).toMatch(/402\sko/);
    expect(facts).toContain('(0,000100 €)');
    expect(facts).toContain('02/09/2026');
  });

  it('says what reading its pictures read and cost, beside the embedding', () => {
    render({
      document: document({ ocr_pages: 12, ocr_tokens: 24_000, ocr_cost_eur: 0.0123 }),
    });
    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(within(row).getByText('spaces.documents.ocr_pages')).toBeInTheDocument();
    expect(within(row).getByText('spaces.documents.ocr_tokens')).toBeInTheDocument();
    expect(row.textContent ?? '').toContain('(0,012300 €)');
    // Every page was read: no unread count, no remedy.
    expect(within(row).queryByText('spaces.documents.ocr_unread')).toBeNull();
    expect(within(row).queryByText('spaces.documents.ocr_unread_hint')).toBeNull();
  });

  it('names the pages it could not read, and what to do', () => {
    render({ document: document({ ocr_pages: 9, ocr_unread_pages: 2 }) });
    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(within(row).getByText('spaces.documents.ocr_unread')).toBeInTheDocument();
    expect(within(row).getByText('spaces.documents.ocr_unread_hint')).toBeInTheDocument();
  });

  it('says nothing of OCR for a document whose words were words', () => {
    render();
    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(within(row).queryByText('spaces.documents.ocr_pages')).toBeNull();
    expect(within(row).queryByText('spaces.documents.ocr_tokens')).toBeNull();
  });

  it('counts the OCR facts with each language plural', async () => {
    const i18n = i18next.createInstance();
    await i18n.init({
      lng: 'en',
      resources: { en: { translation: en }, fr: { translation: fr } },
      interpolation: { escapeValue: false },
    });
    expect(i18n.t('spaces.documents.ocr_pages', { count: 1, formatted: '1' })).toBe(
      '1 page read by OCR'
    );
    expect(i18n.t('spaces.documents.ocr_unread', { count: 3, formatted: '3' })).toBe(
      '3 pages not read'
    );
    expect(i18n.t('spaces.documents.ocr_pages', { lng: 'fr', count: 12, formatted: '12' })).toBe(
      '12 pages lues par OCR'
    );
  });

  it("counts its facts with each language's plural, in the numerals it is given", async () => {
    const i18n = i18next.createInstance();
    await i18n.init({
      lng: 'en',
      resources: { en: { translation: en }, fr: { translation: fr } },
      interpolation: { escapeValue: false },
    });
    expect(i18n.t('spaces.documents.chunk_count', { count: 1, formatted: '1' })).toBe('1 chunk');
    expect(i18n.t('spaces.documents.embedding_tokens', { count: 1000, formatted: '1,000' })).toBe(
      '1,000 tokens'
    );
    expect(i18n.t('spaces.documents.chunk_count', { lng: 'fr', count: 0, formatted: '0' })).toBe(
      '0 fragment'
    );
    expect(
      i18n.t('spaces.documents.chunk_count', { lng: 'fr', count: 1234, formatted: '1 234' })
    ).toBe('1 234 fragments');
  });
});
