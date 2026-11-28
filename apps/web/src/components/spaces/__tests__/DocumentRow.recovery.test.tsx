/**
 * A lost original says how it comes back, by what the document copies (ADR-395 §7).
 *
 * The global stub echoes keys and drops options, which would hide the one
 * thing under test — the remedy interpolated into the sentence. This file
 * renders the REAL English and French catalogues instead: a synced copy is
 * never told « add it again » (a duplicate upload) nor « sync it » (a label's
 * full sync lists its newest threads only), a rendering is never told to be
 * uploaded by hand.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import en from '@/../locales/en/translation.json';
import fr from '@/../locales/fr/translation.json';
import type { RAGDocument, RAGDocumentSourceType } from '@/types/rag-spaces';

const { catalogue } = vi.hoisted(() => ({
  catalogue: { current: {} as Record<string, unknown> },
}));

vi.mock('react-i18next', () => {
  const lookup = (key: string): string | undefined => {
    let node: unknown = catalogue.current;
    for (const part of key.split('.')) {
      if (node === null || typeof node !== 'object' || !(part in node)) return undefined;
      node = (node as Record<string, unknown>)[part];
    }
    return typeof node === 'string' ? node : undefined;
  };
  const t = (key: string, options?: Record<string, unknown>): string =>
    (lookup(key) ?? key).replace(/\{\{(\w+)\}\}/g, (placeholder: string, name: string) =>
      options && name in options ? String(options[name]) : placeholder
    );
  const stub = {
    t,
    i18n: { language: 'en', changeLanguage: vi.fn(), getResourceBundle: () => ({}) },
  };
  return {
    useTranslation: () => stub,
    Trans: ({ children }: { children: React.ReactNode }) => children,
    I18nextProvider: ({ children }: { children: React.ReactNode }) => children,
    initReactI18next: { type: '3rdParty', init: vi.fn() },
  };
});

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
    original_available: false,
    ...over,
  };
}

function render(doc: RAGDocument) {
  return renderWithProviders(
    <DocumentRow
      document={doc}
      selected={false}
      downloadHref="https://api.test/rag-spaces/s1/documents/d1/download"
      onToggle={vi.fn()}
      onDelete={vi.fn()}
      onMove={vi.fn()}
    />
  );
}

const LOST =
  'The original file is no longer stored: the search still uses it, but it can no longer be downloaded or attached to a message.';

describe('DocumentRow — the way back of a lost original', () => {
  beforeEach(() => {
    catalogue.current = en;
  });

  it.each<[RAGDocumentSourceType, string]>([
    ['upload', 'Add it again.'],
    ['drive', 'An administrator can fetch it again from Drive.'],
    ['mail', 'An administrator can fetch it again from Gmail.'],
    ['meeting', 'An administrator can write it again from its meeting.'],
    ['bookmark', 'An administrator can write it again from the kept answer.'],
  ])('a lost %s original names its own remedy', (sourceType, remedy) => {
    render(document({ source_type: sourceType }));

    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(within(row).getByText(`${LOST} ${remedy}`)).toBeInTheDocument();
    expect(row).not.toHaveTextContent('{{');
  });

  it('a synced copy whose indexing found no file is sent to its source, never to an upload', () => {
    render(
      document({
        source_type: 'drive',
        status: 'error',
        error_code: 'file_missing',
        error_message: 'File not found on disk',
      })
    );

    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(
      within(row).getByText(
        'The file is no longer on the server. An administrator can fetch it again from Drive.'
      )
    ).toBeInTheDocument();
    expect(row).not.toHaveTextContent(/upload it again/i);
  });

  it('says the remedy in French too', () => {
    catalogue.current = fr;
    render(document({ source_type: 'mail' }));

    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(
      within(row).getByText(
        'Le fichier d’origine n’est plus conservé : la recherche s’en sert toujours, mais il ne peut plus être téléchargé ni joint à un message. Un administrateur peut le récupérer de nouveau depuis Gmail.'
      )
    ).toBeInTheDocument();
  });
});
