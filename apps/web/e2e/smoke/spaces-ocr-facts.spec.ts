/**
 * A knowledge space's document read by OCR (owner request 2026-11-26): its row says what reading
 * its pictures read and cost beside the embedding, names the pages it could not read with the
 * remedy, and a document whose pictures were not read says why in the person's language.
 */
import { test, expect, idleNotificationStream, waitForHydration } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import type { RAGDocument, RAGSpaceDetail } from '../../src/types/rag-spaces';

const SPACE_ID = '00000000-0000-4000-8000-00000000cc01';

function document(over: Partial<RAGDocument>): RAGDocument {
  return {
    id: 'document-0',
    original_filename: 'PV AG 2017.pdf',
    file_size: 2_400_000,
    content_type: 'application/pdf',
    status: 'ready',
    error_message: null,
    error_code: null,
    chunk_count: 48,
    embedding_model: 'fixture',
    embedding_tokens: 11_520,
    embedding_cost_eur: 0.0017,
    source_type: 'upload',
    drive_file_id: null,
    created_at: '2026-11-26T10:00:00Z',
    ...over,
  };
}

const documents: RAGDocument[] = [
  document({
    id: 'scan',
    ocr_pages: 23,
    ocr_unread_pages: 1,
    ocr_tokens: 61_840,
    ocr_cost_eur: 0.0412,
  }),
  document({
    id: 'photo',
    original_filename: 'Panneau d’affichage.jpg',
    content_type: 'image/jpeg',
    file_size: 3_100_000,
    chunk_count: 2,
    embedding_tokens: 480,
    embedding_cost_eur: 0.0001,
    ocr_pages: 1,
    ocr_tokens: 2_310,
    ocr_cost_eur: 0.0016,
  }),
  document({
    id: 'switched-off',
    original_filename: 'Bail 2009 (scan).pdf',
    status: 'error',
    error_code: 'ocr_too_many_pages',
    error_message: 'More pages of pictures than DOCUMENT_OCR_MAX_PAGES',
    chunk_count: 0,
    embedding_tokens: 0,
    embedding_cost_eur: 0,
  }),
  document({
    id: 'words',
    original_filename: 'Règlement de copropriété.docx',
    content_type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    file_size: 180_000,
  }),
];

const detail: RAGSpaceDetail = {
  id: SPACE_ID,
  name: 'Copropriété',
  description: null,
  is_active: true,
  is_favorite: false,
  kind: null,
  document_count: documents.length,
  ready_document_count: 3,
  total_size: 8_000_000,
  created_at: '2026-11-26T10:00:00Z',
  updated_at: '2026-11-26T10:00:00Z',
  documents,
  active_drive: null,
  drive_sources: [],
  mail_sources: [],
};

test('a document read by OCR says what it read, what it cost and what it could not read', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'en' });
  await mockApi([
    idleNotificationStream,
    { url: '**/api/v1/notifications/broadcasts/unread', json: { broadcasts: [] } },
    { url: '**/api/v1/config', json: appConfig },
    { url: '**/api/v1/rag-spaces', json: { spaces: [detail], total: 1 } },
    { url: '**/api/v1/rag-spaces?*', json: { spaces: [detail], total: 1 } },
    { url: `**/api/v1/rag-spaces/${SPACE_ID}`, json: detail },
  ]);

  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    await page.goto(`/en/dashboard/spaces/${SPACE_ID}`);
    await waitForHydration(page, 'main');

    const scan = page.getByRole('listitem', { name: 'PV AG 2017.pdf' });
    await expect(scan).toContainText('23 pages read by OCR');
    await expect(scan).toContainText('61,840 OCR tokens');
    await expect(scan).toContainText('1 page not read');
    await expect(scan).toContainText('Some pages are pictures LIA could not read');

    const photo = page.getByRole('listitem', { name: 'Panneau d’affichage.jpg' });
    await expect(photo).toContainText('1 page read by OCR');
    await expect(photo).not.toContainText('not read');

    const refused = page.getByRole('listitem', { name: 'Bail 2009 (scan).pdf' });
    await expect(refused).toContainText(
      'This document has more pages of pictures than LIA reads at once on this instance.'
    );

    const words = page.getByRole('listitem', { name: 'Règlement de copropriété.docx' });
    await expect(words).not.toContainText('OCR');

    await page.screenshot({
      path: test.info().outputPath(`spaces-ocr-facts-${width}.png`),
      fullPage: true,
    });
  }
});
