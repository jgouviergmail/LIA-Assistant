/**
 * Settings › External access › Integration guide (spec 2026-11-29 §11.2), through the real query
 * layer: only the HTTP client is replaced. The guide writes in the address the SERVER publishes and
 * nothing else: before the answer the mark reads as itself, a failed read leaves it, and a value
 * that is not a plain URL never enters the markdown (rendered with raw HTML allowed).
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type { ExternalAccessView } from '@/types/external-access';

const http = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { ...original.default, get: http.get } };
});

vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner-1' } }) }));

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: 'fr', changeLanguage: vi.fn() },
  }),
}));

import { ExternalAccessGuide, guideForInstance } from '../ExternalAccessGuide';

const ADDRESS = 'https://api.example.org/api/v1/assistant';
const GUIDE = [
  '# Accès externe',
  '',
  '## 1. Principes',
  '',
  "L'adresse : `{{REST_URL}}`. Attente : {{WAIT_DEFAULT}} s, au plus {{WAIT_MAX}} s.",
  '',
  '```bash',
  'curl -X POST "{{REST_URL}}/messages?wait=50"',
  '```',
].join('\n');

function view(restUrl: string, waits: [number, number] = [25, 90]): ExternalAccessView {
  return {
    enabled: true,
    rest_url: restUrl,
    keys: [],
    full_dispenses: [],
    wait_default_seconds: waits[0],
    wait_max_seconds: waits[1],
  };
}

beforeEach(() => {
  http.get.mockReset();
});

describe('guideForInstance', () => {
  it('writes the address in every mark, code blocks included', () => {
    const text = guideForInstance(GUIDE, view(ADDRESS));
    expect(text).not.toContain('{{REST_URL}}');
    expect(text).toContain(`\`${ADDRESS}\``);
    expect(text).toContain(`"${ADDRESS}/messages?wait=50"`);
  });

  it('keeps the marks until the view is known', () => {
    expect(guideForInstance(GUIDE, undefined)).toBe(GUIDE);
    expect(guideForInstance(GUIDE, view(''))).toContain('`{{REST_URL}}`');
  });

  it("writes this instance's waits, never a guessed one", () => {
    const text = guideForInstance(GUIDE, view(ADDRESS, [40, 60]));
    expect(text).toContain('Attente : 40 s, au plus 60 s.');
    expect(guideForInstance(GUIDE, view(ADDRESS, [Number.NaN, 2.5]))).toContain(
      '{{WAIT_DEFAULT}} s, au plus {{WAIT_MAX}} s'
    );
  });

  it.each([
    'https://x.example/<img src=x onerror=alert(1)>',
    'https://x.example/`</code><script>alert(1)</script>',
    'https://x.example/a b',
    'https://x.example/"quoted"',
    "https://x.example/it's",
    'https://x.example/$&',
    'javascript:alert(1)',
    'ftp://x.example/assistant',
  ])('never writes in a value that is not a plain URL: %s', hostile => {
    expect(guideForInstance(GUIDE, view(hostile))).toContain('`{{REST_URL}}`');
  });

  it('accepts a port, an IPv6 host and a container name', () => {
    expect(guideForInstance(GUIDE, view('http://[::1]:8000/api/v1/assistant'))).toContain(
      '`http://[::1]:8000/api/v1/assistant`'
    );
    expect(guideForInstance(GUIDE, view('http://lia_api:8000/api/v1/assistant'))).toContain(
      '`http://lia_api:8000/api/v1/assistant`'
    );
  });
});

describe('the guide page', () => {
  it('shows the mark before the answer, then the address the server gives', async () => {
    let answer: (value: ExternalAccessView) => void = () => undefined;
    http.get.mockImplementation(
      () => new Promise<ExternalAccessView>(resolve => (answer = resolve))
    );
    renderWithProviders(<ExternalAccessGuide lng="fr" content={GUIDE} />);

    expect(screen.getByText('{{REST_URL}}')).toBeInTheDocument();
    await waitFor(() =>
      expect(http.get).toHaveBeenCalledWith('/external-access', expect.anything())
    );
    answer(view(ADDRESS));

    expect(await screen.findByText(ADDRESS)).toBeInTheDocument();
    expect(screen.queryByText('{{REST_URL}}')).not.toBeInTheDocument();
  });

  it('keeps the mark when the read fails, never a guessed address', async () => {
    http.get.mockRejectedValue(new ApiError('boom', 500));
    renderWithProviders(<ExternalAccessGuide lng="fr" content={GUIDE} />);

    await waitFor(() => expect(http.get).toHaveBeenCalled());
    expect(screen.getByText('{{REST_URL}}')).toBeInTheDocument();
  });

  it('is titled by the section and leads back to it', async () => {
    http.get.mockResolvedValue(view(ADDRESS));
    renderWithProviders(<ExternalAccessGuide lng="fr" content={GUIDE} />);

    expect(
      screen.getByRole('heading', { level: 1, name: 'settings.external_access.title' })
    ).toBeInTheDocument();
    const back = screen.getByRole('link', { name: 'settings.shell.back' });
    expect(back).toHaveAttribute('href', '/fr/dashboard/settings?section=external-access');
    // The markdown's own title is the page's header: GuideMarkdown starts at section 1.
    expect(screen.getByRole('heading', { level: 2, name: '1. Principes' })).toBeInTheDocument();
  });
});
