/**
 * Proactive feedback chips (interest + heartbeat notifications).
 *
 * The contract under test is the failure path (owner arbitration 2026-07-30):
 * the vote is optimistic and FINAL in the UI — a failed submission is logged
 * by the mutation hook but never surfaces an error toast (older notifications
 * may have no matching backend row; shouting about a preference ping is worse
 * than dropping it).
 */

import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { useState } from 'react';
import userEvent from '@testing-library/user-event';
import { ICON_STYLES, type IconStyle } from '@/lib/icon-style';
import { IconStyleContext } from '@/lib/icon-style-context';

const mutateMock = vi.hoisted(() => vi.fn());
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: () => ({ mutate: mutateMock }),
}));

const toastMock = vi.hoisted(() => ({
  success: vi.fn(),
  info: vi.fn(),
  error: vi.fn(),
}));
vi.mock('sonner', () => ({ toast: toastMock }));

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

import { TooltipProvider } from '@/components/ui/tooltip';
import {
  proactiveFeedbackAnswerKey,
  ProactiveFeedbackButtons,
  ProactiveFeedbackChips,
  proactiveVerdictsOf,
  type ProactiveFeedbackVerdict,
} from '../ProactiveFeedbackButtons';

function FeedbackHarness({ style }: { style: IconStyle }) {
  const [verdict, setVerdict] = useState<ProactiveFeedbackVerdict>();
  return (
    <TooltipProvider>
      <IconStyleContext.Provider value={style}>
        <ProactiveFeedbackButtons
          kind="heartbeat"
          targetId="11111111-1111-4111-8111-111111111111"
          onFeedbackSubmitted={setVerdict}
          submittedVerdict={verdict}
        />
        <button type="button">Next action</button>
      </IconStyleContext.Provider>
    </TooltipProvider>
  );
}

function renderChips(onFeedbackSubmitted = vi.fn()) {
  render(
    <TooltipProvider>
      <ProactiveFeedbackButtons
        kind="heartbeat"
        targetId="11111111-1111-4111-8111-111111111111"
        onFeedbackSubmitted={onFeedbackSubmitted}
      />
    </TooltipProvider>
  );
  return onFeedbackSubmitted;
}

describe('ProactiveFeedbackButtons', () => {
  beforeEach(() => {
    mutateMock.mockReset();
    toastMock.success.mockClear();
    toastMock.info.mockClear();
    toastMock.error.mockClear();
  });

  it.each(ICON_STYLES)('keeps the final keyboard verdict visible with %s icons', async style => {
    mutateMock.mockResolvedValue(undefined);
    const keyboard = userEvent.setup();
    render(<FeedbackHarness style={style} />);
    const like = screen.getByRole('button', { name: 'heartbeat.feedback.like' });
    const dislike = screen.getByRole('button', { name: 'heartbeat.feedback.dislike' });
    expect(like).not.toHaveClass('border-primary', 'bg-primary/10');
    expect(like.querySelector('svg')).toHaveAttribute('data-icon-name', 'ThumbsUp');
    expect(dislike.querySelector('svg')).toHaveAttribute('data-icon-name', 'ThumbsDown');
    expect(like.querySelector('svg')).toHaveAttribute('data-icon-style', style);
    await keyboard.tab();
    expect(like).toHaveFocus();
    expect(like).toHaveClass('focus-visible:ring-2', 'focus-visible:ring-ring');
    await keyboard.keyboard('{Enter}');
    await waitFor(() => expect(mutateMock).toHaveBeenCalledOnce());
    expect(like).toHaveAttribute('aria-pressed', 'true');
    expect(like).toHaveClass('border-primary', 'bg-primary/10', 'dark:bg-primary/15');
    expect(dislike).toHaveAttribute('aria-pressed', 'false');
    expect(dislike).not.toHaveClass('border-primary', 'bg-primary/10');
    // Locked without `disabled`: the chip the verdict was given on keeps the keyboard.
    expect(like).not.toBeDisabled();
    expect(like).toHaveAttribute('aria-disabled', 'true');
    expect(dislike).toHaveAttribute('aria-disabled', 'true');
    expect(like).toHaveFocus();
    await keyboard.tab();
    expect(dislike).toHaveFocus();
    await keyboard.keyboard('{Enter}');
    await keyboard.tab();
    expect(screen.getByRole('button', { name: 'Next action' })).toHaveFocus();
    fireEvent.click(dislike);
    expect(mutateMock).toHaveBeenCalledOnce();
    expect(dislike).toHaveAttribute('aria-pressed', 'false');
  });

  it('acknowledges the vote optimistically and submits it', async () => {
    mutateMock.mockResolvedValue(undefined);
    const onSubmitted = renderChips();

    fireEvent.click(screen.getByRole('button', { name: 'heartbeat.feedback.like' }));

    expect(onSubmitted).toHaveBeenCalledWith('thumbs_up');
    expect(toastMock.success).toHaveBeenCalledWith('heartbeat.feedback.liked');
    await waitFor(() =>
      expect(mutateMock).toHaveBeenCalledWith(
        '/heartbeat/notifications/11111111-1111-4111-8111-111111111111/feedback',
        { feedback: 'thumbs_up' }
      )
    );
  });

  it('NEVER shows an error toast when the submission fails', async () => {
    mutateMock.mockRejectedValue(new Error('404 notification not found'));
    const onSubmitted = renderChips();

    fireEvent.click(screen.getByRole('button', { name: 'heartbeat.feedback.dislike' }));

    // The optimistic lock and neutral acknowledgement still happen…
    expect(onSubmitted).toHaveBeenCalledWith('thumbs_down');
    expect(toastMock.info).toHaveBeenCalledWith('heartbeat.feedback.disliked');
    await waitFor(() => expect(mutateMock).toHaveBeenCalled());
    // …but the failure stays out of the user's face.
    expect(toastMock.error).not.toHaveBeenCalled();
  });

  it('locks the chips once a verdict is recorded', () => {
    render(
      <TooltipProvider>
        <ProactiveFeedbackButtons
          kind="heartbeat"
          targetId="11111111-1111-4111-8111-111111111111"
          onFeedbackSubmitted={vi.fn()}
          submittedVerdict="thumbs_up"
        />
      </TooltipProvider>
    );
    const like = screen.getByRole('button', { name: 'heartbeat.feedback.like' });
    expect(like).toBeDisabled();
    expect(like).toHaveAttribute('aria-pressed', 'true');
    expect(like).toHaveClass('border-primary', 'bg-primary/10');
  });
});

/**
 * The chips alone: what the guided tour shows of a verdict, with no notification behind it.
 * They are the very chips of the chat, so a demonstration cannot drift from the real thing —
 * and they ask nothing of the server.
 */
describe('ProactiveFeedbackChips — the chips without their transport', () => {
  beforeEach(() => {
    mutateMock.mockReset();
    toastMock.success.mockReset();
    toastMock.info.mockReset();
  });

  const renderAlone = (props: Partial<Parameters<typeof ProactiveFeedbackChips>[0]> = {}) => {
    const onChoose = vi.fn();
    render(
      <TooltipProvider>
        <ProactiveFeedbackChips kind="interest" onChoose={onChoose} {...props} />
      </TooltipProvider>
    );
    return onChoose;
  };

  it('draws the verdicts of a kind, under the chat’s own names', () => {
    renderAlone();

    expect(screen.getAllByRole('button').map(chip => chip.getAttribute('aria-label'))).toEqual([
      'interests.feedback.like',
      'interests.feedback.dislike',
      'interests.feedback.block',
    ]);
  });

  it('reports the verdict chosen and sends nothing by itself', async () => {
    const onChoose = renderAlone();

    await userEvent.click(screen.getByRole('button', { name: 'interests.feedback.block' }));

    expect(onChoose).toHaveBeenCalledWith('block');
    expect(mutateMock).not.toHaveBeenCalled();
    expect(toastMock.success).not.toHaveBeenCalled();
    expect(toastMock.info).not.toHaveBeenCalled();
  });

  it('keeps a verdict given here focusable and refuses the others', async () => {
    const onChoose = renderAlone({ kind: 'heartbeat', submittedVerdict: 'thumbs_up', busy: true });
    const [like, dislike] = screen.getAllByRole('button');

    expect(like).toHaveAttribute('aria-pressed', 'true');
    expect(like).not.toBeDisabled();
    expect(dislike).toHaveAttribute('aria-disabled', 'true');
    expect(dislike).not.toBeDisabled();
    await userEvent.click(dislike);
    expect(onChoose).not.toHaveBeenCalled();
  });

  it('names the verdicts of each kind and the words that acknowledge them', () => {
    expect(proactiveVerdictsOf('heartbeat')).toEqual(['thumbs_up', 'thumbs_down']);
    expect(proactiveVerdictsOf('interest')).toEqual(['thumbs_up', 'thumbs_down', 'block']);
    expect(proactiveFeedbackAnswerKey('heartbeat', 'thumbs_down')).toBe(
      'heartbeat.feedback.disliked'
    );
    expect(proactiveFeedbackAnswerKey('interest', 'block')).toBe('interests.feedback.blocked');
  });
});
