/**
 * What the person confirms is drawn from the proposal's answer, read through the door.
 *
 * A side that names no operation (the « before » of a creation) is a dash; a side that
 * names one the page cannot read is a dash too, never a guess, and the refusal is said.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { reportRefusedAnswer } = vi.hoisted(() => ({ reportRefusedAnswer: vi.fn() }));
vi.mock('@/lib/server-answer', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/server-answer')>()),
  reportRefusedAnswer,
}));
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

import { render, screen, waitFor, within } from '@testing-library/react';

import type { SmsProposal } from '@/types/sms';

import { SmsConfirmation, type SmsConfirmationActions } from '../SmsConfirmation';

function proposal(overrides: Partial<SmsProposal>): SmsProposal {
  return {
    command_id: '00000000-0000-4000-8000-000000000001',
    operation_id: 'sms_preferences.update',
    content_digest: 'a'.repeat(64),
    before: {},
    after: {},
    expires_at: '2099-01-01T00:00:00Z',
    ...overrides,
  };
}

function actions(value: SmsProposal): SmsConfirmationActions {
  return {
    proposal: value,
    busy: false,
    confirm: vi.fn(async () => {}),
    cancel: vi.fn(async () => {}),
  };
}

function side(name: string): HTMLElement {
  const heading = screen.getByRole('heading', { name });
  const section = heading.closest('section');
  if (!section) throw new Error(`no section under ${name}`);
  return section;
}

beforeEach(() => reportRefusedAnswer.mockClear());

describe('SmsConfirmation', () => {
  it('draws both sides of a change and says nothing', async () => {
    render(
      <SmsConfirmation
        actions={actions(
          proposal({
            before: { sms_preferences: { ingestion_enabled: false, assistant_enabled: false } },
            after: { sms_preferences: { ingestion_enabled: true, assistant_enabled: false } },
          })
        )}
      />
    );

    expect(within(side('sms.before')).getAllByText('sms.off')).toHaveLength(2);
    expect(within(side('sms.after')).getByText('sms.on')).toBeVisible();
    await Promise.resolve();
    expect(reportRefusedAnswer).not.toHaveBeenCalled();
  });

  it('reads an empty side as a dash, which is no refusal', async () => {
    render(
      <SmsConfirmation
        actions={actions(
          proposal({
            operation_id: 'sms_token.create',
            after: { ingestion_token_to_create: { label: 'Phone', source_id: null } },
          })
        )}
      />
    );

    expect(within(side('sms.before')).getByText('—')).toBeVisible();
    expect(within(side('sms.after')).getByText('Phone')).toBeVisible();
    await Promise.resolve();
    expect(reportRefusedAnswer).not.toHaveBeenCalled();
  });

  it('says a side it cannot read and draws a dash, never a guess', async () => {
    render(
      <SmsConfirmation
        actions={actions(
          proposal({
            operation_id: 'sms_sender_block.update',
            // A newer server renamed the flag: the scope names the operation, unreadably.
            after: { sms_sender_block: { sender: '+33600000000', is_blocked: true } },
          })
        )}
      />
    );

    expect(within(side('sms.after')).getByText('—')).toBeVisible();
    expect(screen.queryByText('+33600000000')).not.toBeInTheDocument();
    await waitFor(() =>
      expect(reportRefusedAnswer).toHaveBeenCalledExactlyOnceWith(
        { method: 'POST', endpoint: '/sms/commands', part: 'sms_command_scope' },
        'invalid_union'
      )
    );
  });
});
