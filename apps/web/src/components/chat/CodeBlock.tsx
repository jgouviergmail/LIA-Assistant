'use client';

/**
 * CodeBlock — syntax-highlighted code block with copy-to-clipboard.
 *
 * Used by MarkdownContent to render every `pre > code` block — a fence with or
 * without a language, an indented block, a raw <pre><code>.
 *
 * Features:
 * - Lazy-loaded PrismAsyncLight highlighter + per-language registration
 * - Dark/light theme auto-detected via next-themes
 * - Copy button (Copy → Check toggle) with toast + i18n
 * - Graceful fallback: plain <pre> while highlighter loads, on unknown langs, and for a
 *   text too long to colour (`COLOURED_MAX_CHARS`)
 * - A long line stays reachable AND says so: the scroll box wears a classic,
 *   always-visible scrollbar (`.code-scroll`) and the frame announces its
 *   overflow (`data-overflowing`, `data-scrolled-end`) so the stylesheet can
 *   fade the right edge while there is more to the right — measured
 *   2026-09-17: the box scrolled, and nothing showed it.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { Copy, Check } from '@/lib/icons';
import { toast } from 'sonner';
import { useTranslation } from 'react-i18next';
import { useTheme } from 'next-themes';
import { Tooltip, TooltipTrigger, TooltipContent } from '@/components/ui/tooltip';
import { readScrollBoxOverflow, type OverflowState } from '@/lib/scroll-box';
import { SyntaxHighlighter, LANGUAGE_LOADERS, loadStyle, type PrismStyle } from './codeblock-lazy';

/**
 * Past this length a text is drawn as it is, uncoloured. A page can carry its data beside
 * its code (ADR-428), and colouring makes an element of every token: measured 2026-12-25 in
 * Chrome on a desktop, 532 KB took 2.9 s and froze the tab when the JavaScript colours were
 * already loaded, 0.1 s as plain text. Under it, a block still draws in under a second.
 */
export const COLOURED_MAX_CHARS = 100_000;

interface CodeBlockProps {
  language: string;
  children: string;
}

/**
 * Track whether the frame's `<pre>` overflows horizontally and whether it is
 * scrolled to its end. The `<pre>` is found by query because the highlighter
 * owns it: re-measured when the highlighter swaps in for the fallback
 * (`highlighted` flips), when the code changes (streaming), on resize, and on
 * scroll.
 */
function useScrollBoxOverflow(
  highlighted: boolean,
  code: string
): {
  frameRef: React.RefObject<HTMLDivElement | null>;
  state: OverflowState;
} {
  const frameRef = useRef<HTMLDivElement | null>(null);
  const [state, setState] = useState<OverflowState>({ overflowing: false, scrolledEnd: true });

  useEffect(() => {
    const box = frameRef.current?.querySelector<HTMLElement>('.code-scroll');
    if (!box) return;
    // Same values, same object: a streaming block re-measures on every token
    // and must not re-render the frame when nothing changed.
    const measure = () =>
      setState(prev => {
        const next = readScrollBoxOverflow(box);
        return prev.overflowing === next.overflowing && prev.scrolledEnd === next.scrolledEnd
          ? prev
          : next;
      });
    measure();
    box.addEventListener('scroll', measure, { passive: true });
    const observer =
      typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => measure());
    observer?.observe(box);
    return () => {
      box.removeEventListener('scroll', measure);
      observer?.disconnect();
    };
  }, [highlighted, code]);

  return { frameRef, state };
}

export function CodeBlock({ language, children }: CodeBlockProps) {
  const { t } = useTranslation();
  const { resolvedTheme } = useTheme();
  const [copied, setCopied] = useState(false);
  const [style, setStyle] = useState<PrismStyle | null>(null);
  const [langReady, setLangReady] = useState(false);

  // Load theme (dark/light) and register the language lazily.
  // Re-runs on theme change but not on content change, so it does not thrash
  // during token-by-token SSE streaming.
  useEffect(() => {
    let cancelled = false;
    loadStyle(resolvedTheme === 'dark').then(loaded => {
      if (!cancelled) setStyle(loaded);
    });
    const langKey = language.toLowerCase();
    const loader = LANGUAGE_LOADERS[langKey];
    if (loader) {
      loader().then(mod => {
        if (!cancelled) {
          SyntaxHighlighter.registerLanguage(langKey, mod.default);
          setLangReady(true);
        }
      });
    } else {
      // Unknown language — skip highlighting, fall back to plain <pre>
      if (!cancelled) setLangReady(true);
    }
    return () => {
      cancelled = true;
    };
  }, [language, resolvedTheme]);

  const langKnown = Boolean(LANGUAGE_LOADERS[language.toLowerCase()]);
  const highlighted =
    Boolean(style) && langReady && langKnown && children.length <= COLOURED_MAX_CHARS;
  const { frameRef, state } = useScrollBoxOverflow(highlighted, children);

  const handleCopy = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(children);
      setCopied(true);
      toast.success(t('chat.code.copied'));
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error(t('chat.message.error'));
    }
  }, [children, t]);

  const fallback = (
    <pre className="code-scroll p-3 bg-muted/20">
      <code className="text-sm font-mono text-foreground block">{children}</code>
    </pre>
  );

  return (
    <div
      data-code-block=""
      className="my-3 rounded-lg overflow-hidden border border-border/50 shadow-sm"
    >
      <div className="flex items-center justify-between px-3 py-1 text-xs font-mono bg-muted/50 text-muted-foreground border-b border-border/50">
        <span>{language}</span>
        <Tooltip>
          <TooltipTrigger asChild>
            <button
              type="button"
              onClick={handleCopy}
              className="p-1 rounded-lg hover:bg-muted transition-colors [&>.app-icon]:size-4 [&>.app-icon]:-m-0.5"
              aria-label={t('chat.code.copy')}
            >
              {copied ? <Check className="h-3 w-3 text-success" /> : <Copy className="h-3 w-3" />}
            </button>
          </TooltipTrigger>
          <TooltipContent>{t('chat.code.copy')}</TooltipContent>
        </Tooltip>
      </div>
      <div
        ref={frameRef}
        className="code-scroll-frame"
        data-overflowing={state.overflowing ? 'true' : 'false'}
        data-scrolled-end={state.scrolledEnd ? 'true' : 'false'}
      >
        {highlighted && style ? (
          <SyntaxHighlighter
            language={language.toLowerCase()}
            style={style}
            className="code-scroll"
            customStyle={{
              margin: 0,
              padding: '0.75rem',
              background: 'transparent',
              // Follows the reader's text scale like every stylesheet size.
              fontSize: 'calc(0.875rem * var(--lia-text-scale, 1))',
            }}
            codeTagProps={{
              // Keep the fallback's line boxes when lazy highlighting resolves.
              className: 'text-sm font-mono block',
            }}
          >
            {children}
          </SyntaxHighlighter>
        ) : (
          fallback
        )}
      </div>
    </div>
  );
}
