'use client';

/**
 * The live view of a page handed to the person (ADR-403): they see it and act on it themselves.
 *
 * A tap on the picture lands where the finger is; words are typed into the field the page
 * focused; keys move and send; a dialog the page opens is answered here. « I'm done » ends the
 * view (keeping the sign-in when asked) and hands back to the chat; « Cancel » lets go and
 * keeps nothing. Keyboard users drive with the field and the keys: Tab moves through the page.
 * On a phone the view takes the whole screen, and the page is laid out for the box it is shown
 * in: a phone's page, legible, with fields a finger can tap.
 *
 * What is typed goes to the page alone: the field is outside the selection assist (no
 * dictation, no AI act), and the phone's keyboard neither corrects, capitalises nor checks it.
 */

import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
  type WheelEvent,
} from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowDown, ArrowUp, Check, CornerDownLeft, Hand, Loader2, X } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { useLiveView } from '@/hooks/useLiveView';
import {
  fitChanged,
  frameFit,
  tapPosition,
  type BrowserTakeoverCard,
  type FrameFit,
  type LiveOutcome,
} from '@/lib/browser-takeover';

const PREFIX = 'chat.browser_takeover';
/** How far a scroll button moves the page, in pixels. */
const SCROLL_STEP = 400;
/** How long the box must keep its size (a rotation, a keyboard) before the page follows it. */
const FIT_SETTLE_MS = 150;
const KEYS = ['Tab', 'Enter', 'Backspace', 'Escape'] as const;

export function BrowserLiveView({
  card,
  onClose,
  onEnded,
}: {
  card: BrowserTakeoverCard;
  onClose: () => void;
  /** Told once how the view ended: the card follows (done, or a page that no longer waits). */
  onEnded: (outcome: LiveOutcome) => void;
}) {
  const { t } = useTranslation();
  const live = useLiveView(card.takeover_id);
  const { state } = live;
  const [text, setText] = useState('');
  const [keep, setKeep] = useState(false);
  const keepId = useId();
  const textId = useId();
  const imageRef = useRef<HTMLImageElement>(null);
  // A state, not a ref: the dialog's portal mounts the box after this component's first commit.
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  const finishedRef = useRef(false);
  const { fit } = live;

  // The page is laid out for the box it is shown in, again whenever the box settles elsewhere.
  useEffect(() => {
    if (!box || typeof ResizeObserver === 'undefined') return;
    let sent: FrameFit | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const observer = new ResizeObserver(() => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const size = frameFit(box.getBoundingClientRect());
        if (size && fitChanged(sent, size)) {
          sent = size;
          fit(size.width, size.height);
        }
      }, FIT_SETTLE_MS);
    });
    observer.observe(box);
    return () => {
      clearTimeout(timer);
      observer.disconnect();
    };
  }, [box, fit]);

  // The card hears how the view ended once — whatever re-renders follow.
  useEffect(() => {
    if (state.outcome !== null && !finishedRef.current) {
      finishedRef.current = true;
      onEnded(state.outcome);
    }
  }, [state.outcome, onEnded]);

  const onTap = (event: MouseEvent<HTMLButtonElement>) => {
    const box = imageRef.current?.getBoundingClientRect();
    const position = box ? tapPosition(event.clientX, event.clientY, box) : null;
    if (position) live.tap(position.x, position.y);
  };
  const onWheel = (event: WheelEvent<HTMLButtonElement>) => live.scroll(Math.round(event.deltaY));
  const onType = (event: FormEvent) => {
    event.preventDefault();
    if (!text) return;
    live.typeText(text);
    setText('');
  };
  const ended = state.status === 'ended' || state.status === 'failed';

  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent className="flex h-[100dvh] max-w-none flex-col gap-3 p-3 sm:h-[90dvh] sm:max-w-4xl sm:p-4">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Hand className="h-4 w-4 text-primary" aria-hidden />
            {t(`${PREFIX}.live_title`, { site: card.site })}
          </DialogTitle>
          <DialogDescription>{t(`${PREFIX}.privacy_note`)}</DialogDescription>
        </DialogHeader>

        <div
          ref={setBox}
          className="min-h-0 flex-1 overflow-auto rounded-lg border bg-muted"
          aria-busy={state.status === 'connecting'}
        >
          {state.frame ? (
            <button
              type="button"
              className="block w-full cursor-crosshair focus-visible:ring-2 focus-visible:ring-ring"
              aria-label={t(`${PREFIX}.tap_label`, { site: card.site })}
              onClick={onTap}
              onWheel={onWheel}
              disabled={ended}
            >
              {/* eslint-disable-next-line @next/next/no-img-element -- a live data: frame, never optimized or stored */}
              <img
                ref={imageRef}
                src={state.frame}
                alt={t(`${PREFIX}.live_image_alt`, { site: card.site })}
                className="h-auto w-full select-none"
                draggable={false}
              />
            </button>
          ) : (
            <p className="flex items-center gap-2 p-6 text-sm text-muted-foreground" role="status">
              {state.status === 'connecting' && (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              )}
              {t(`${PREFIX}.status_${state.status}`)}
            </p>
          )}
        </div>

        {state.dialog !== null && (
          <div
            role="alertdialog"
            aria-label={t(`${PREFIX}.dialog_title`)}
            className="space-y-2 rounded-lg border p-3"
          >
            <p className="text-sm font-medium">{t(`${PREFIX}.dialog_title`)}</p>
            <p className="break-words text-sm">{state.dialog}</p>
            <div className="flex gap-2">
              <Button type="button" size="sm" onClick={() => live.answerDialog(true)}>
                {t(`${PREFIX}.dialog_ok`)}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => live.answerDialog(false)}
              >
                {t(`${PREFIX}.dialog_cancel`)}
              </Button>
            </div>
          </div>
        )}

        {ended ? (
          <div className="space-y-3" role="status">
            <p className="text-sm">{t(`${PREFIX}.outcome_${state.outcome ?? 'failed'}`)}</p>
            <Button type="button" variant="outline" onClick={onClose}>
              {t(`${PREFIX}.close`)}
            </Button>
          </div>
        ) : (
          <div className="space-y-3">
            {state.refused && (
              <p className="text-xs text-warning" role="status">
                {t(`${PREFIX}.refused`)}
              </p>
            )}
            <form className="flex items-end gap-2" onSubmit={onType}>
              <div className="min-w-0 flex-1 space-y-1">
                <label htmlFor={textId} className="block text-xs text-muted-foreground">
                  {t(`${PREFIX}.text_label`)}
                </label>
                <Input
                  id={textId}
                  value={text}
                  onChange={event => setText(event.target.value)}
                  autoComplete="off"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  data-selection-assist="off"
                  maxLength={1000}
                  placeholder={t(`${PREFIX}.text_placeholder`)}
                />
              </div>
              <Button type="submit" disabled={state.status !== 'live'}>
                {t(`${PREFIX}.type`)}
              </Button>
            </form>
            <div className="flex flex-wrap gap-2">
              {KEYS.map(key => (
                <Button
                  key={key}
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => live.pressKey(key)}
                  disabled={state.status !== 'live'}
                >
                  {key === 'Enter' && <CornerDownLeft className="h-4 w-4" aria-hidden />}
                  {t(`${PREFIX}.key_${key.toLowerCase()}`)}
                </Button>
              ))}
              <Button
                type="button"
                size="sm"
                variant="outline"
                aria-label={t(`${PREFIX}.scroll_up`)}
                onClick={() => live.scroll(-SCROLL_STEP)}
                disabled={state.status !== 'live'}
              >
                <ArrowUp className="h-4 w-4" aria-hidden />
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                aria-label={t(`${PREFIX}.scroll_down`)}
                onClick={() => live.scroll(SCROLL_STEP)}
                disabled={state.status !== 'live'}
              >
                <ArrowDown className="h-4 w-4" aria-hidden />
              </Button>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-3">
              <label htmlFor={keepId} className="flex items-center gap-2 text-sm">
                <Checkbox
                  id={keepId}
                  checked={keep}
                  onChange={event => setKeep(event.target.checked)}
                />
                {t(`${PREFIX}.keep_signed_in`, { site: card.site })}
              </label>
              <div className="flex gap-2">
                <Button type="button" variant="outline" onClick={live.cancel}>
                  <X className="h-4 w-4" aria-hidden />
                  {t(`${PREFIX}.cancel`)}
                </Button>
                <Button
                  type="button"
                  onClick={() => live.finish(keep)}
                  disabled={state.status !== 'live'}
                >
                  <Check className="h-4 w-4" aria-hidden />
                  {t(`${PREFIX}.done`)}
                </Button>
              </div>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
