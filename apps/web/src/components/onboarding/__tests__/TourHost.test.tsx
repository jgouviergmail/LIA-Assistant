/**
 * TourHost — the person's own companion presents the tour: the style this
 * device keeps, the body the person chose, at one of the renderer's own sizes.
 * The companion itself is not the tour's to change; what is checked is what
 * the tour asks of it.
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { modelAssets } from '@/components/eyes/model/catalogue';
import { useEyesWidgetStore } from '@/stores/eyesWidgetStore';

import { TourHost } from '../TourHost';
import { inTour } from './tour-test-kit';

const body = vi.hoisted(() => ({ isMale: false }));
vi.mock('@/hooks/useLiaGender', () => ({
  useLiaGender: () => ({ isMale: body.isMale, mounted: true }),
}));
vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => true }));

// The application is built with the App Router's `next/dynamic` (a `React.lazy` under a
// `Suspense`, whose fallback is what « until the renderer arrives » shows); under vitest the
// name resolves to the Pages Router's. The tests run the one production runs.
vi.mock('next/dynamic', async () => {
  const appDynamic = await import('next/dist/shared/lib/app-dynamic');
  return { default: appDynamic.default };
});

// The renderer writes down what it was asked: its drawing has its own tests.
vi.mock('@/components/eyes/EyesFace', () => ({
  EyesFace: (props: Record<string, unknown>) => (
    <span data-testid="companion" data-asked={JSON.stringify(props)} />
  ),
}));

async function asked(): Promise<Record<string, unknown>> {
  const companion = await screen.findByTestId('companion');
  return JSON.parse(companion.getAttribute('data-asked') ?? '{}') as Record<string, unknown>;
}

beforeEach(() => {
  body.isMale = false;
  useEyesWidgetStore.setState({ style: 'bip3d' });
});

// FIRST in the file, on purpose: the renderer is fetched once, so only the first render of the
// file sees it on its way.
describe('TourHost, before its renderer has arrived', () => {
  it('holds the place with the model’s still picture, then gives it to the companion', async () => {
    useEyesWidgetStore.setState({ style: 'moss3d' });

    const { container } = render(<TourHost line="Bonjour !" expression="neutral" />, {
      wrapper: inTour(),
    });

    expect(screen.queryByTestId('companion')).not.toBeInTheDocument();
    expect(container.querySelector('img')).toHaveAttribute(
      'src',
      modelAssets('moss3d', 'female').still
    );

    expect(await screen.findByTestId('companion')).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
  });
});

describe('TourHost', () => {
  it('draws the companion this device keeps, in the body the person chose', async () => {
    useEyesWidgetStore.setState({ style: 'oscar3d' });
    body.isMale = true;

    render(<TourHost line="Bonjour !" expression="joy" />, { wrapper: inTour() });

    expect(await asked()).toMatchObject({ styleId: 'oscar3d', variant: 'male', expression: 'joy' });
  });

  it('looks at the person and never dozes off while they read', async () => {
    render(<TourHost line="Bonjour !" expression="neutral" />, { wrapper: inTour() });

    expect(await asked()).toMatchObject({ gaze: null, allowSleep: false });
  });

  it.each([
    [false, 'regular', 'lg'],
    [true, 'regular', 'md'],
    [false, 'hero', 'xl'],
    [true, 'hero', 'lg'],
  ] as const)(
    'with a narrow frame %s and a %s host, asks for the size %s',
    async (narrow, size, preset) => {
      render(<TourHost line="Bonjour !" expression="neutral" size={size} />, {
        wrapper: inTour({ tour: { narrow } }),
      });

      expect(await asked()).toMatchObject({ size: preset });
    }
  );

  it('keeps silent until it is told to speak, the room of its line already taken', () => {
    const { container, rerender } = render(
      <TourHost line="Bonjour !" expression="sleep" speaking={false} />,
      { wrapper: inTour() }
    );

    expect(screen.queryByText('Bonjour !', { selector: '.sr-only' })).not.toBeInTheDocument();
    expect(container.querySelector('[data-tour-typed]')).toBeNull();
    expect(container.querySelector('[data-tour-ghost]')).toHaveTextContent('Bonjour !');

    rerender(<TourHost line="Bonjour !" expression="neutral" speaking />);

    expect(screen.getByText('Bonjour !', { selector: '.sr-only' })).toBeInTheDocument();
  });

  it('says its line', () => {
    render(<TourHost line="Tu n’auras pas à te répéter." expression="neutral" />, {
      wrapper: inTour(),
    });

    expect(
      screen.getByText('Tu n’auras pas à te répéter.', { selector: '.sr-only' })
    ).toBeInTheDocument();
  });
});
