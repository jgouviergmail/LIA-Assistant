import { act, renderHook, fireEvent } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { useWritingNavigation } from '../useWritingNavigation';

type NavigationDraft = Parameters<typeof useWritingNavigation>[0];

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }));
beforeEach(() => push.mockReset());

function link() {
  const anchor = document.createElement('a');
  anchor.href = '/en/dashboard/writing';
  document.body.append(anchor);
  return anchor;
}

function navigation(props: NavigationDraft, answer = false) {
  const confirmLeave = vi.fn(async () => answer);
  const view = renderHook((draft: NavigationDraft) => useWritingNavigation(draft, confirmLeave), {
    initialProps: props,
  });
  return { ...view, confirmLeave };
}

it('holds a link until the last edited content is acknowledged', () => {
  const save = vi.fn(async () => {});
  const props: NavigationDraft = {
    dirty: true,
    status: 'saved',
    save,
  };
  const view = navigation(props);
  const anchor = link();
  expect(fireEvent.click(anchor)).toBe(false);
  expect(save).toHaveBeenCalledTimes(1);
  expect(push).not.toHaveBeenCalled();
  view.rerender({ ...props, status: 'saving' });
  expect(push).not.toHaveBeenCalled();
  view.rerender({ ...props, dirty: false });
  expect(push).toHaveBeenCalledExactlyOnceWith('/en/dashboard/writing');
  expect(view.confirmLeave).not.toHaveBeenCalled();
  anchor.remove();
});

it('leaves the failed draft on screen and cancels the deferred navigation', () => {
  const props: NavigationDraft = {
    dirty: true,
    status: 'saved',
    save: vi.fn(async () => {}),
  };
  const view = navigation(props);
  const anchor = link();
  fireEvent.click(anchor);
  view.rerender({ ...props, status: 'error' });
  view.rerender({ ...props, dirty: false });
  expect(push).not.toHaveBeenCalled();
  expect(view.confirmLeave).not.toHaveBeenCalled();
  anchor.remove();
});

it.each(['error', 'conflict', 'quota', 'invalid'] as const)(
  'asks before leaving a draft whose save ended in « %s », and follows the link only on a yes',
  async status => {
    const save = vi.fn(async () => {});
    const props: NavigationDraft = { dirty: true, status, save };
    const anchor = link();

    const staying = navigation(props, false);
    expect(fireEvent.click(anchor), 'the link is held, never followed over the draft').toBe(false);
    await act(async () => {});
    expect(staying.confirmLeave).toHaveBeenCalledOnce();
    expect(push).not.toHaveBeenCalled();
    // A save that cannot succeed is not attempted again behind the question.
    expect(save).not.toHaveBeenCalled();
    staying.unmount();

    const leaving = navigation(props, true);
    fireEvent.click(anchor);
    await act(async () => {});
    expect(leaving.confirmLeave).toHaveBeenCalledOnce();
    expect(push).toHaveBeenCalledExactlyOnceWith('/en/dashboard/writing');
    anchor.remove();
  }
);

it('lets every link through once nothing is left to save', () => {
  const view = navigation({ dirty: false, status: 'saved', save: vi.fn(async () => {}) });
  const anchor = link();
  let held = true;
  anchor.addEventListener('click', event => {
    held = event.defaultPrevented;
    // jsdom cannot navigate: the click is ended here, after the guard has had its say.
    event.preventDefault();
  });
  fireEvent.click(anchor);
  expect(held, 'the guard leaves the click alone').toBe(false);
  expect(view.confirmLeave).not.toHaveBeenCalled();
  expect(push).not.toHaveBeenCalled();
  anchor.remove();
});
