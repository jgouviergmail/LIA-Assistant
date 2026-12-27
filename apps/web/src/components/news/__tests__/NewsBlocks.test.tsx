import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { NewsLocaleView } from '@/types/news';
import { NewsBlocks } from '../NewsBlocks';

// The echoing `t` of the suite, showing here what a sentence was given to say.
const { translation } = vi.hoisted(() => ({
  translation: {
    t: (key: string, values?: Record<string, string>) =>
      values ? `${key}(${Object.values(values).join(',')})` : key,
    i18n: { language: 'fr' },
  },
}));
vi.mock('react-i18next', () => ({ useTranslation: () => translation }));

const SURVEY = 'L’enquête a réuni 12 000 personnes dans tout le pays.';
const ORIGINAL = '調査には全国から1200人が参加しました。';
const QUOTE = 'The committee will publish its final recommendations.';
const view: NewsLocaleView = {
  language: 'fr',
  title: 'Un titre',
  preview: '',
  preview_truncated: false,
  blocks: [
    { id: 'method', kind: 'paragraph', text: 'Une méthode de mesure plus précise.' },
    { id: 'survey', kind: 'paragraph', text: SURVEY },
    { id: 'quote', kind: 'quote', text: QUOTE },
  ],
  content_kind: 'full',
  translated_at: '2026-12-24T20:00:00Z',
};

describe('News blocks', () => {
  it('draws each block alone when nothing is in doubt', () => {
    const { container } = render(<NewsBlocks view={view} lng="fr" sourceLanguage="ja" />);

    expect(screen.queryByRole('note')).toBeNull();
    expect([...container.firstElementChild!.children].map(node => node.id)).toEqual([
      'news-block-method',
      'news-block-survey',
      'news-block-quote',
    ]);
    expect(document.getElementById('news-block-quote')).not.toHaveAttribute('lang');
  });

  it('says a figure in doubt right after its block, with the publisher’s words in their language', () => {
    const marked: NewsLocaleView = {
      ...view,
      marks: [{ kind: 'figures', block_id: 'survey', original: ORIGINAL }],
    };
    render(<NewsBlocks view={marked} lng="fr" sourceLanguage="ja" />);

    // The translation stays what is shown: the publisher's words stand beside it.
    const block = document.getElementById('news-block-survey');
    expect(block).toHaveTextContent(SURVEY);
    const note = screen.getByRole('note');
    expect(block?.nextElementSibling).toBe(note);
    expect(within(note).getByText('news.reader.marks.figures')).toBeVisible();
    expect(within(note).getByText(ORIGINAL)).toHaveAttribute('lang', 'ja');
    // The other blocks say nothing.
    expect(screen.getAllByRole('note')).toHaveLength(1);
  });

  it('declares no language on the publisher’s words when the source names none', () => {
    const marked: NewsLocaleView = {
      ...view,
      marks: [{ kind: 'figures', block_id: 'survey', original: ORIGINAL }],
    };
    render(<NewsBlocks view={marked} lng="fr" sourceLanguage={null} />);

    expect(screen.getByText(ORIGINAL)).not.toHaveAttribute('lang');
  });

  it('names the language a block was left in, and declares it on the block', () => {
    const marked: NewsLocaleView = {
      ...view,
      marks: [{ kind: 'language', block_id: 'quote', language: 'en' }],
    };
    render(<NewsBlocks view={marked} lng="fr" sourceLanguage="ja" />);

    const block = document.getElementById('news-block-quote');
    expect(block).toHaveAttribute('lang', 'en');
    expect(block).toHaveTextContent(QUOTE);
    // Named in the reader's language, whatever the browser's.
    expect(screen.getByRole('note')).toHaveTextContent('news.reader.marks.language(anglais)');
  });

  it('says both doubts of one block', () => {
    const marked: NewsLocaleView = {
      ...view,
      // An English reader's view: the language is named as English names it.
      language: 'en',
      marks: [
        { kind: 'figures', block_id: 'quote', original: ORIGINAL },
        { kind: 'language', block_id: 'quote', language: 'en' },
      ],
    };
    render(<NewsBlocks view={marked} lng="en" sourceLanguage="ja" />);

    expect(screen.getAllByRole('note').map(note => note.textContent)).toEqual([
      `news.reader.marks.figures${ORIGINAL}`,
      'news.reader.marks.language(English)',
    ]);
  });
});
