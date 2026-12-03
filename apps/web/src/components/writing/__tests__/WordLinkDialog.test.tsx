/**
 * The link of a Word document's words (owner request 2026-12-03): « Link » in the formatting bar
 * opens a dialog that reads the address as people type it, asks the words at a caret, and changes
 * or takes off a link the selection is in — the engine makes the link.
 */
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';

vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const translation = (await import('../../../../locales/en/translation.json')).default;
  const i18n = createInstance();
  await i18n.init({ lng: 'en', resources: { en: { translation } } });
  return { useTranslation: () => ({ t: i18n.t.bind(i18n) }) };
});

import { WordFormatBar } from '../WordFormatBar';
import { WordLinkDialog, type WordLinkDialogProps } from '../WordLinkDialog';

function dialog(over: Partial<WordLinkDialogProps> = {}) {
  const props: WordLinkDialogProps = {
    lng: 'en',
    hasSelection: false,
    current: null,
    onLink: vi.fn(),
    onClose: vi.fn(),
    ...over,
  };
  return { ...renderWithProviders(<WordLinkDialog {...props} />), props };
}

const words = en.writing.link;

describe('WordLinkDialog', () => {
  it('at a caret, writes the words typed as the link, the address read as people type it', async () => {
    const { user, props } = dialog();
    expect(screen.getByRole('dialog', { name: words.title })).toHaveAccessibleDescription(
      words.atCaret
    );
    await user.type(screen.getByRole('textbox', { name: words.address }), 'example.org/plan');
    await user.type(screen.getByRole('textbox', { name: words.words }), '  the plan ');
    await user.click(screen.getByRole('button', { name: words.add }));
    expect(props.onLink).toHaveBeenCalledExactlyOnceWith('https://example.org/plan', 'the plan');
    expect(props.onClose).toHaveBeenCalledOnce();
  });

  it('at a caret with no words, lets the address be its own words', async () => {
    const { user, props } = dialog();
    await user.type(screen.getByRole('textbox', { name: words.address }), 'ana@example.org');
    await user.click(screen.getByRole('button', { name: words.add }));
    expect(props.onLink).toHaveBeenCalledExactlyOnceWith('mailto:ana@example.org', undefined);
  });

  it('on selected words, asks the address alone: the selection is the words', async () => {
    const { user, props } = dialog({ hasSelection: true });
    expect(screen.getByRole('dialog', { name: words.title })).toHaveAccessibleDescription(
      words.onSelection
    );
    expect(screen.queryByRole('textbox', { name: words.words })).toBeNull();
    await user.type(screen.getByRole('textbox', { name: words.address }), 'https://example.org');
    await user.keyboard('{Enter}');
    expect(props.onLink).toHaveBeenCalledExactlyOnceWith('https://example.org', undefined);
  });

  it('refuses an address nobody should follow, and says so until it is changed', async () => {
    const { user, props } = dialog({ hasSelection: true });
    const address = screen.getByRole('textbox', { name: words.address });
    await user.type(address, 'javascript:alert(1)');
    await user.click(screen.getByRole('button', { name: words.add }));
    expect(props.onLink).not.toHaveBeenCalled();
    expect(props.onClose).not.toHaveBeenCalled();
    expect(address).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByText(words.refused)).toBeInTheDocument();
    await user.type(address, 'x');
    expect(screen.queryByText(words.refused)).toBeNull();
  });

  it('on a link already there, changes its address or takes it off, its words kept', async () => {
    const changed = dialog({ current: 'https://old.example' });
    expect(screen.getByRole('dialog', { name: words.editTitle })).toHaveAccessibleDescription(
      words.onLink
    );
    expect(screen.queryByRole('textbox', { name: words.words })).toBeNull();
    const address = screen.getByRole('textbox', { name: words.address });
    expect(address).toHaveValue('https://old.example');
    await changed.user.clear(address);
    await changed.user.type(address, 'new.example');
    await changed.user.click(screen.getByRole('button', { name: words.save }));
    expect(changed.props.onLink).toHaveBeenCalledExactlyOnceWith('https://new.example', undefined);
    changed.unmount();

    const removed = dialog({ current: 'https://old.example' });
    await removed.user.click(screen.getByRole('button', { name: words.remove }));
    expect(removed.props.onLink).toHaveBeenCalledExactlyOnceWith(null);
    expect(removed.props.onClose).toHaveBeenCalledOnce();
  });

  it('closes on cancel with nothing set', async () => {
    const { user, props } = dialog();
    await user.click(screen.getByRole('button', { name: en.writing.cancel }));
    expect(props.onClose).toHaveBeenCalledOnce();
    expect(props.onLink).not.toHaveBeenCalled();
  });

  it('names itself in English and in French', () => {
    expect(en.writing.formatting.link).toBe('Link');
    expect(fr.writing.formatting.link).toBe('Lien');
    expect(en.writing.link.title).toBe('Add a link');
    expect(fr.writing.link.title).toBe('Ajouter un lien');
    expect(fr.writing.link.remove).toBe('Retirer le lien');
  });
});

describe('WordFormatBar — the link', () => {
  /** The bar, unfolded as the person opens it beside the document. */
  async function bar(current: string | null, onLink = vi.fn()) {
    const rendered = renderWithProviders(
      <WordFormatBar
        lng="en"
        disabled={false}
        hasSelection
        formatting={{}}
        onFormat={vi.fn()}
        onParagraph={vi.fn()}
        link={{ current, onLink }}
      />
    );
    const fold = rendered.container.querySelector('summary');
    if (!fold) throw new Error('The formatting bar renders no fold');
    await rendered.user.click(fold);
    return rendered;
  }

  it('says the selection is in a link, and opens the dialog on it', async () => {
    const onLink = vi.fn();
    const { user } = await bar('https://old.example', onLink);
    const button = screen.getByRole('button', { name: en.writing.formatting.link });
    expect(button).toHaveAttribute('aria-pressed', 'true');
    await user.click(button);
    expect(screen.getByRole('dialog', { name: words.editTitle })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: words.remove }));
    expect(onLink).toHaveBeenCalledExactlyOnceWith(null);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('offers the link outside one too, unpressed', async () => {
    await bar(null);
    expect(screen.getByRole('button', { name: en.writing.formatting.link })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
  });
});
