import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { DebugPanelErrorBoundary } from '../errors/DebugPanelErrorBoundary';
import { logger } from '@/lib/logger';

afterEach(() => vi.restoreAllMocks());
function Fault(): never {
  throw new Error('PRIVATE_SOURCE_VALUE');
}

it('contains a rendering fault without displaying or logging source content', () => {
  vi.spyOn(console, 'error').mockImplementation(() => {}); // React reports this deliberately thrown fixture.
  const logged = vi.spyOn(logger, 'error').mockImplementation(() => {});
  const business = vi.fn();
  render(
    <>
      <button onClick={business}>Continue chat</button>
      <DebugPanelErrorBoundary>
        <Fault />
      </DebugPanelErrorBoundary>
    </>
  );
  fireEvent.click(screen.getByText('Continue chat'));
  expect(business).toHaveBeenCalledOnce();
  expect(document.body).not.toHaveTextContent('PRIVATE_SOURCE_VALUE');
  expect(
    logged.mock.calls
      .flat()
      .map(value => (value instanceof Error ? value.message : JSON.stringify(value)))
      .join(' ')
  ).not.toContain('PRIVATE_SOURCE_VALUE');
});
