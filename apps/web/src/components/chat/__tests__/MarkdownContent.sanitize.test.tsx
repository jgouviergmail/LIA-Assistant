/**
 * MarkdownContent — XSS sanitization boundary (rehype-sanitize).
 *
 * The LLM can relay verbatim third-party content (email bodies, fetched web
 * pages, MCP tool output) in HTML mode; rehype-raw parses it. These tests pin
 * the sanitize schema: attack vectors are stripped while every category of
 * legitimate markup (cards, callouts, action buttons, sentinels, KaTeX,
 * collapsibles, tel: links) survives.
 */

import { describe, it, expect, vi } from 'vitest';
import { render } from '@testing-library/react';

import { MarkdownContent } from '../MarkdownContent';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

describe('MarkdownContent — XSS vectors stripped', () => {
  it('strips <script> tags including their content', () => {
    const { container } = render(
      <MarkdownContent content={'before <script>window.hacked = true;</script> after'} />
    );
    expect(container.querySelector('script')).toBeNull();
    expect(container.textContent).not.toContain('window.hacked');
    expect(container.textContent).toContain('before');
    expect(container.textContent).toContain('after');
  });

  it('strips <iframe> (incl. srcdoc payloads)', () => {
    const { container } = render(
      <MarkdownContent content={'<iframe srcdoc="<script>x()</script>"></iframe>'} />
    );
    expect(container.querySelector('iframe')).toBeNull();
  });

  it('drops inline event handlers', () => {
    const { container } = render(
      <MarkdownContent content={'<img src="https://example.com/a.png" onerror="alert(1)">'} />
    );
    const img = container.querySelector('img');
    expect(img).not.toBeNull();
    expect(img?.getAttribute('onerror')).toBeNull();
  });

  it('drops javascript: URLs (schema + urlTransform double layer)', () => {
    const { container } = render(
      <MarkdownContent content={'<a href="javascript:alert(1)">x</a>'} />
    );
    const link = container.querySelector('a');
    expect(link?.getAttribute('href') || '').not.toContain('javascript');
  });

  it('strips <form> elements', () => {
    const { container } = render(
      <MarkdownContent content={'<form action="https://evil.example"><input name="q"></form>'} />
    );
    expect(container.querySelector('form')).toBeNull();
  });

  it('renders malformed surrogates instead of throwing (parse5 CVE-2026-133245)', () => {
    // An HTML block: its text goes through parse5, which a Markdown paragraph's does not.
    const { container } = render(
      <MarkdownContent content={'<div>before \uDC00\uDC00 after</div>'} />
    );
    expect(container.textContent).toContain('before');
    expect(container.textContent).toContain('after');
  });

  it('drops event handlers on newly allowed tags (ADR-177)', () => {
    const { container } = render(
      <MarkdownContent content={'<mark onmouseover="alert(1)">x</mark>'} />
    );
    const mark = container.querySelector('mark');
    expect(mark).not.toBeNull();
    expect(mark?.getAttribute('onmouseover')).toBeNull();
  });

  it('strips legacy inline <style> blocks without leaking CSS as text', () => {
    // Messages predating the externalized .lia-response CSS carry this block.
    const { container } = render(
      <MarkdownContent content={'<style>.lia-response h2 { color: red; }</style><p>hello</p>'} />
    );
    expect(container.querySelector('style')).toBeNull();
    expect(container.textContent).not.toContain('color: red');
    expect(container.textContent).toContain('hello');
  });
});

describe('MarkdownContent — legitimate markup survives', () => {
  it('keeps named native task progress while stripping its handlers', () => {
    const { getByRole } = render(
      <MarkdownContent
        content={
          '<progress class="lia-task__completion" value="13" max="20" aria-label="Subtasks" onmouseover="alert(1)">13/20</progress>'
        }
      />
    );
    const progress = getByRole('progressbar', { name: 'Subtasks' });
    expect(progress).toHaveAttribute('value', '13');
    expect(progress).toHaveAttribute('max', '20');
    expect(progress).not.toHaveAttribute('onmouseover');
  });
  it('keeps rich-HTML response structure with classes', () => {
    const { container } = render(
      <MarkdownContent
        content={'<div class="lia-response"><h2>Titre</h2><p class="lia-callout">note</p></div>'}
      />
    );
    expect(container.querySelector('.lia-response')).not.toBeNull();
    expect(container.querySelector('.lia-callout')).not.toBeNull();
  });

  it('keeps card title link classes (defaultSchema constrains a.className)', () => {
    // Regression: defaultSchema allows a.className ONLY as data-footnote-backref,
    // which stripped .lia-card__title and rendered the title as a blue link.
    const { container } = render(
      <MarkdownContent
        content={'<a href="/x" class="lia-card__title lia-title-underline">Titre</a>'}
      />
    );
    const link = container.querySelector('a');
    expect(link).not.toBeNull();
    expect(link?.className).toContain('lia-card__title');
  });

  it('keeps card action buttons with data-action', () => {
    const { container } = render(
      <MarkdownContent
        content={'<button type="button" class="lia-btn" data-action="confirm">OK</button>'}
      />
    );
    const button = container.querySelector('button');
    expect(button).not.toBeNull();
    expect(button?.getAttribute('data-action')).toBe('confirm');
  });

  it('keeps the MCP app sentinel div with data-registry-id', () => {
    // The components mapping intercepts this AFTER the rehype pipeline —
    // the sentinel and its registry id must survive sanitization.
    const { container } = render(
      <MarkdownContent content={'<div class="lia-mcp-app" data-registry-id="reg_1">…</div>'} />
    );
    // Interception replaces the div with the widget placeholder (Suspense
    // fallback in tests) — presence of the placeholder proves survival.
    expect(container.textContent).toContain('mcp_apps.loading');
  });

  it('keeps collapsible details/summary with open attribute', () => {
    const { container } = render(
      <MarkdownContent
        content={
          '<details class="lia-collapsible" open><summary>plus</summary><p>corps</p></details>'
        }
      />
    );
    const details = container.querySelector('details');
    expect(details).not.toBeNull();
    expect(details?.hasAttribute('open')).toBe(true);
  });

  it('keeps tel: links (click-to-call)', () => {
    const { container } = render(
      <MarkdownContent content={'<a href="tel:+33612345678">+33612345678</a>'} />
    );
    expect(container.querySelector('a')?.getAttribute('href')).toBe('tel:+33612345678');
    expect(container.querySelector('a')).toHaveTextContent('06.12.34.56.78');
  });

  it('preserves phone-like code and URL query values while formatting prose', () => {
    const { container } = render(
      <MarkdownContent
        content={
          '<p>Call +33612345678</p><code>+33612345678</code><a href="https://example.test/?phone=+33612345678">site</a>'
        }
      />
    );
    expect(container.querySelector('p')).toHaveTextContent('06.12.34.56.78');
    expect(container.querySelector('code')).toHaveTextContent('+33612345678');
    expect(container.querySelector('a')).toHaveAttribute(
      'href',
      'https://example.test/?phone=+33612345678'
    );
  });

  it.each([
    ['mark', '<p>avant <mark>décisif</mark> après</p>', 'mark'],
    [
      'caption',
      '<table><caption>Comparatif</caption><tbody><tr><td>x</td></tr></tbody></table>',
      'caption',
    ],
    ['abbr', '<p><abbr title="Application Programming Interface">API</abbr></p>', 'abbr[title]'],
    ['time', '<p><time datetime="2026-08-12">12 août</time></p>', 'time[datetime]'],
    ['figure', '<figure><figcaption>Légende</figcaption></figure>', 'figure > figcaption'],
  ])('keeps inert enrichment tag <%s> (ADR-177)', (_tag, content, selector) => {
    const { container } = render(<MarkdownContent content={content} />);
    expect(container.querySelector(selector)).not.toBeNull();
  });

  it('keeps inline style attributes used by cards', () => {
    const { container } = render(
      <MarkdownContent content={'<span style="opacity:0.7">meta</span>'} />
    );
    expect(container.querySelector('span')?.getAttribute('style')).toContain('opacity');
  });

  it('KaTeX still renders after sanitization (plugin order)', () => {
    const { container } = render(<MarkdownContent content={'$$a + b$$'} />);
    expect(container.querySelector('.katex')).not.toBeNull();
  });
});
