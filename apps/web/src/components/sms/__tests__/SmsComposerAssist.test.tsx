/**
 * Writing an SMS with LIA (spec 2026-11-18, § 5.9; ADR-372): an answer offers « Suggest a reply »,
 * the assistant's own writer, reading the thread with the person's SMS assistant consent; without
 * it the line says why and links to the setting, and nothing is asked. Words already written can be
 * changed or translated, as in the Tools' composers. A proposal changes nothing until the person
 * chooses it; only their click sends. Nothing stands where the assists are off.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import type { SmsSendingStatus } from '@/types/sms';

const { post, bounds, config } = vi.hoisted(() => ({
  post: vi.fn(),
  bounds: { value: { textMax: 100, instructionMax: 100, dictates: false } as object | null },
  config: {
    value: {
      features: { sms_enabled: true, tool_assists_enabled: true },
      capabilities: { sms: { enabled: true }, tool_assists: { enabled: true } },
    } as object,
  },
}));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { post },
}));
vi.mock('@/hooks/useAppConfig', () => ({ useAppConfig: () => ({ config: config.value }) }));
vi.mock('@/components/selection-assist/useWritingAssistBounds', () => ({
  useWritingAssistBounds: () => bounds.value,
}));

import { SmsComposerAssist } from '../SmsComposerAssist';

const OPEN = 'workbench.assist.writing.open';
const REPLY = 'sms.assist.reply';
const ASK = 'workbench.assist.writing.ask';
const USE = 'workbench.assist.writing.use';
const ADD = 'workbench.assist.writing.add';

const STATUS = { assistant_reads: true } as SmsSendingStatus;

function draw({
  text = '',
  inReplyTo = 's1',
  reads = true,
}: { text?: string; inReplyTo?: string; reads?: boolean } = {}) {
  const onText = vi.fn();
  const rendered = renderWithProviders(
    <SmsComposerAssist
      lng="fr"
      status={{ ...STATUS, assistant_reads: reads }}
      inReplyTo={inReplyTo || undefined}
      text={text}
      onText={onText}
    />
  );
  return { ...rendered, onText };
}

async function lines(user: ReturnType<typeof draw>['user']) {
  await user.click(screen.getByRole('button', { name: OPEN }));
  return (await screen.findAllByRole('menuitem')).map(item => item.textContent);
}

beforeEach(() => {
  post.mockReset();
  post.mockResolvedValue({ text: 'Oui, vers 20 h !', usage: null });
  bounds.value = { textMax: 100, instructionMax: 100, dictates: false };
  config.value = {
    features: { sms_enabled: true, tool_assists_enabled: true },
    capabilities: { sms: { enabled: true }, tool_assists: { enabled: true } },
  };
});

describe('SmsComposerAssist', () => {
  it('stands nowhere the assists publish no bounds', () => {
    bounds.value = null;

    const { container } = draw();

    expect(container).toBeEmptyDOMElement();
  });

  it('stands nowhere the operator switched the assists off', () => {
    config.value = {
      features: { sms_enabled: true, tool_assists_enabled: true },
      capabilities: { sms: { enabled: true }, tool_assists: { enabled: false } },
    };

    const { container } = draw();

    expect(container).toBeEmptyDOMElement();
  });

  it('offers a suggested answer to a received SMS', async () => {
    const { user } = draw();

    expect(await lines(user)).toEqual([REPLY]);
  });

  it('asks the assistant’s writer with the person’s instruction, and fills the field on use', async () => {
    const { user, onText } = draw();

    await lines(user);
    await user.click(screen.getByRole('menuitem', { name: REPLY }));
    await user.type(screen.getByRole('textbox'), 'dis oui');
    await user.click(screen.getByRole('button', { name: ASK }));

    expect(await screen.findByText('Oui, vers 20 h !')).toBeInTheDocument();
    expect(post.mock.calls[0][0]).toBe('/tool-assists/sms/reply');
    expect(post.mock.calls[0][1]).toEqual({ message_id: 's1', instruction: 'dis oui' });
    // Nothing changed yet: the person chooses.
    expect(onText).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: USE }));
    expect(onText).toHaveBeenCalledWith('Oui, vers 20 h !');
  });

  it('suggests without an instruction too', async () => {
    const { user } = draw();

    await lines(user);
    await user.click(screen.getByRole('menuitem', { name: REPLY }));
    await user.click(screen.getByRole('button', { name: ASK }));

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toEqual({ message_id: 's1', instruction: null });
  });

  it('adds a proposal after the words already written when asked to', async () => {
    const { user, onText } = draw({ text: 'Coucou' });

    await lines(user);
    await user.click(screen.getByRole('menuitem', { name: REPLY }));
    await user.click(screen.getByRole('button', { name: ASK }));
    await user.click(await screen.findByRole('button', { name: ADD }));

    expect(onText).toHaveBeenCalledWith('Coucou\nOui, vers 20 h !');
  });

  it('says why without the SMS assistant consent, links to the setting, and asks nothing', async () => {
    const { user } = draw({ reads: false });

    await lines(user);
    await user.click(screen.getByRole('menuitem', { name: REPLY }));

    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('sms.assist.consent');
    const link = screen.getByRole('link', { name: 'sms.assist.consent_link' });
    expect(link.getAttribute('href')).toContain('sms');
    expect(screen.queryByRole('button', { name: ASK })).toBeNull();
    expect(post).not.toHaveBeenCalled();
  });

  it('changes or translates words already written, a new SMS offering no answer', async () => {
    const { user } = draw({ text: 'Coucou', inReplyTo: '' });

    expect(await lines(user)).toEqual([
      'workbench.assist.writing.tones.fix',
      'workbench.assist.writing.tones.shorter',
      'workbench.assist.writing.tones.formal',
      'workbench.assist.writing.tones.warm',
      'workbench.assist.writing.translate',
    ]);
  });

  it('offers nothing on a new SMS with nothing written yet', () => {
    const { container } = draw({ inReplyTo: '' });

    expect(container).toBeEmptyDOMElement();
  });
});
