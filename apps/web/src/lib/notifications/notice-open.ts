/**
 * Where « open » takes a notice of the banner (ADR-406): the message in its discussion,
 * or the received SMS in the SMS page.
 *
 * A chat notice leaves a jump for the discussion that holds its message
 * (`requestDiscussionJump`): the discussion arriving on screen shows the page ending at
 * it, and one already on screen takes it at once. Main opens without its id, an annex
 * by `?conversation=`. An SMS opens on its own row (`?message=`), as the SMS toast does.
 */
import { requestDiscussionJump } from '@/lib/discussion-jump';
import { discussionRoute } from '@/lib/notification-discussion';
import type { Notice } from '@/types/notifications';

/**
 * The route a notice opens, without the language prefix (the localized router adds it).
 *
 * @param notice - The notice to open.
 * @returns The chat (Main or the annex) or the SMS page, on the notice's message.
 */
export function noticeRoute(notice: Notice): string {
  const target = notice.target;
  if (target.kind === 'sms') {
    return `/dashboard/sms?message=${encodeURIComponent(target.message_id)}`;
  }
  return discussionRoute(target.main ? null : target.conversation_id);
}

/**
 * Open a notice: leave the chat its jump, then go there.
 *
 * @param notice - The notice to open.
 * @param go - The localized router's `push`.
 */
export function openNotice(notice: Notice, go: (href: string) => void): void {
  const target = notice.target;
  if (target.kind === 'chat') {
    // No words were searched: the arriving view marks nothing, it only shows the message.
    requestDiscussionJump({
      conversationId: target.conversation_id,
      createdAt: target.message_created_at,
      term: '',
    });
  }
  go(noticeRoute(notice));
}
