'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useConfirm } from '@/components/ui/use-confirm';
import type { CardCompositionDraft } from '@/types/card-actions';
import type { ReplyContextDraft } from '@/types/reply';

interface Options {
  initialMessage?: string;
  initialComposition?: CardCompositionDraft;
  /** A reply restored with its draft's words (ADR-381 amendment 2026-12-11). */
  initialReply?: ReplyContextDraft;
  saveDraft: (text: string, composition?: CardCompositionDraft, reply?: ReplyContextDraft) => void;
  disabled: boolean;
}

/**
 * What the composer holds beside its words — a card's composition or a reply to one
 * of LIA's messages, never both: choosing one drops the other.
 *
 * A composition lives with its text (an emptied field drops it); a reply lives until
 * the person removes it, chooses another context, prefills the field, or a send
 * carrying it leaves.
 */
export function useComposerContext({
  initialMessage = '',
  initialComposition,
  initialReply,
  saveDraft,
  disabled,
}: Options) {
  const { t } = useTranslation();
  const { confirm, confirmDialog } = useConfirm();
  const [composition, setComposition] = useState<CardCompositionDraft | null>(() =>
    initialComposition?.text === initialMessage ? initialComposition : null
  );
  const [reply, setReply] = useState<ReplyContextDraft | null>(() => initialReply ?? null);
  const [prefill, setPrefill] = useState({ text: '', nonce: 0 });
  const current = useRef(initialMessage);
  const selected = useRef(composition);
  const replied = useRef(reply);
  const pending = useRef(false);
  const blocked = useRef(disabled);
  useEffect(() => {
    blocked.current = disabled;
  }, [disabled]);

  const changeSelection = useCallback((value: CardCompositionDraft | null) => {
    selected.current = value;
    setComposition(value);
  }, []);
  const changeReply = useCallback((value: ReplyContextDraft | null) => {
    replied.current = value;
    setReply(value);
  }, []);
  const onTextChange = useCallback(
    (text: string) => {
      current.current = text;
      const next = text.trim() && selected.current ? { ...selected.current, text } : null;
      changeSelection(next);
      if (replied.current) saveDraft(text, undefined, replied.current);
      else saveDraft(text, next ?? undefined);
    },
    [changeSelection, saveDraft]
  );
  const prefillText = useCallback(
    (text: string) => {
      changeSelection(null);
      changeReply(null);
      current.current = text;
      setPrefill(value => ({ text, nonce: value.nonce + 1 }));
      saveDraft(text);
    },
    [changeSelection, changeReply, saveDraft]
  );
  const removeComposition = useCallback(() => {
    changeSelection(null);
    saveDraft(current.current);
  }, [changeSelection, saveDraft]);
  const onCompose = useCallback(
    async (draft: CardCompositionDraft) => {
      if (pending.current || blocked.current) return;
      pending.current = true;
      const before = current.current;
      try {
        if (before.trim() && before !== draft.text) {
          const confirmed = await confirm({
            title: t('chat.card_actions.replace_title'),
            description: t('chat.card_actions.replace_description'),
            confirmLabel: t('chat.card_actions.replace_confirm'),
            destructive: false,
          });
          if (!confirmed || current.current !== before || blocked.current) return;
        }
        changeReply(null);
        changeSelection(draft);
        current.current = draft.text;
        setPrefill(value => ({ text: draft.text, nonce: value.nonce + 1 }));
        saveDraft(draft.text, draft);
      } finally {
        pending.current = false;
      }
    },
    [changeReply, changeSelection, confirm, saveDraft, t]
  );
  /** Answer one of LIA's messages: the words stay, the field takes the caret. */
  const chooseReply = useCallback(
    (value: ReplyContextDraft) => {
      if (blocked.current) return;
      changeSelection(null);
      changeReply(value);
      setPrefill(previous => ({ text: current.current, nonce: previous.nonce + 1 }));
      saveDraft(current.current, undefined, value);
    },
    [changeSelection, changeReply, saveDraft]
  );
  const removeReply = useCallback(() => {
    changeReply(null);
    saveDraft(current.current);
  }, [changeReply, saveDraft]);
  /**
   * The send carrying this reply has left: the composer lets it go, never before — a
   * send that never leaves keeps it. A reply the person chose since stays.
   */
  const releaseSentReply = useCallback(
    (sent: ReplyContextDraft) => {
      if (replied.current?.message_id !== sent.message_id) return;
      removeReply();
    },
    [removeReply]
  );
  return {
    composition,
    reply,
    prefill,
    onCompose,
    onAvailableCompose: disabled ? undefined : onCompose,
    onTextChange,
    prefillText,
    removeComposition,
    chooseReply,
    removeReply,
    releaseSentReply,
    /** Whether a reply can be chosen now: the same lock as a card composition. */
    replyAvailable: !disabled,
    confirmDialog,
  };
}

export function composerContextDisabled(
  locks: { input: boolean; apiUsable: boolean },
  hitlBlocked: boolean
): boolean {
  return locks.input || !locks.apiUsable || hitlBlocked;
}
