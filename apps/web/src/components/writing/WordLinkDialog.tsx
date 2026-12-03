'use client';

/**
 * The link of a Word document's words (owner request 2026-12-03): the address, read as people
 * type it (`linkOf`, the composer's own rule — a scheme added where none was typed, and nothing
 * anybody should not follow); at a caret, the words that become the link (the address when left
 * empty); on a link already there, its address to change, and the way to take it off, its words
 * kept. The engine makes the link (`NativeWordSession.link`).
 */
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Link } from '@/lib/icons';
import { linkOf } from '@/lib/link-address';

export interface WordLinkDialogProps {
  lng: Language;
  /** The words are selected: the link wraps them, and no words are asked. */
  hasSelection: boolean;
  /** The address of the link the selection is in, to change or take off. */
  current: string | null;
  /** Sets the link (`text` at a caret only), or takes it off (`href` null). */
  onLink: (href: string | null, text?: string) => void;
  onClose: () => void;
}

export function WordLinkDialog({
  lng,
  hasSelection,
  current,
  onLink,
  onClose,
}: WordLinkDialogProps) {
  const { t } = useTranslation(lng);
  const [typed, setTyped] = useState(current ?? '');
  const [words, setWords] = useState('');
  const [refused, setRefused] = useState(false);
  // At a caret with no link under it, the words to link are asked; a selection is the words.
  const asksWords = !hasSelection && current === null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const address = linkOf(typed);
    if (!address) {
      setRefused(true);
      return;
    }
    onLink(address, asksWords && words.trim() ? words.trim() : undefined);
    onClose();
  };

  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Link className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            {t(current === null ? 'writing.link.title' : 'writing.link.editTitle')}
          </DialogTitle>
          <DialogDescription>
            {t(
              current !== null
                ? 'writing.link.onLink'
                : asksWords
                  ? 'writing.link.atCaret'
                  : 'writing.link.onSelection'
            )}
          </DialogDescription>
        </DialogHeader>
        <form className="space-y-3" onSubmit={submit}>
          <Input
            label={t('writing.link.address')}
            value={typed}
            inputMode="url"
            autoComplete="off"
            placeholder="https://"
            error={refused ? t('writing.link.refused') : undefined}
            onChange={event => {
              setTyped(event.target.value);
              setRefused(false);
            }}
          />
          {asksWords && (
            <Input
              label={t('writing.link.words')}
              value={words}
              autoComplete="off"
              onChange={event => setWords(event.target.value)}
            />
          )}
          <DialogFooter className="gap-2">
            {current !== null && (
              <Button
                type="button"
                variant="outline"
                className="sm:mr-auto"
                onClick={() => {
                  onLink(null);
                  onClose();
                }}
              >
                {t('writing.link.remove')}
              </Button>
            )}
            <Button type="button" variant="outline" onClick={onClose}>
              {t('writing.cancel')}
            </Button>
            <Button type="submit">
              {t(current === null ? 'writing.link.add' : 'writing.link.save')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
