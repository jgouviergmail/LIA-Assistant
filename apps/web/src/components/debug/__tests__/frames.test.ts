import { describe, expect, it } from 'vitest';
import { DEFAULT_EVENT_BYTES, debugFrames, type DebugFrame } from '../frames';

async function decode(text: string, stride: number, eventBytes?: number): Promise<DebugFrame[]> {
  const bytes = new TextEncoder().encode(text);
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (let offset = 0; offset < bytes.length; offset += stride)
        controller.enqueue(bytes.slice(offset, offset + stride));
      controller.close();
    },
  });
  const reader = stream.getReader();
  try {
    const result: DebugFrame[] = [];
    for await (const frame of debugFrames(reader, () => true, eventBytes)) result.push(frame);
    return result;
  } finally {
    reader.releaseLock();
  }
}

describe('diagnostic framing at transport boundaries', () => {
  it.each([1, 2, 3, 7, 4096])('preserves UTF-8 and CRLF at chunk size %s', async stride => {
    expect(
      await decode(': alive\r\n\r\nevent: observation\r\ndata: {"word":"été 中"}\r\n\r\n', stride)
    ).toEqual([{ event: 'observation', data: '{"word":"été 中"}' }]);
  });
  it('does not impose a stream-size limit on many individually bounded frames', async () => {
    expect(await decode('event: gap\ndata: {"dropped":1}\n\n'.repeat(2000), 65536)).toHaveLength(
      2000
    );
  });
  it('rejects a multibyte overflow even when its character count fits', async () => {
    await expect(decode('data: ' + '中'.repeat(12000), 50000, 32768)).rejects.toThrow(RangeError);
  });
  it('holds a frame to the lease bound, whole up to it, in linear slices', async () => {
    const body = `{"text":"${'é'.repeat(100_000)}"}`;
    const [frame] = await decode(`event: observation\ndata: ${body}\n\n`, 4096);
    expect(frame).toEqual({ event: 'observation', data: body });
    const oversized = `event: observation\ndata: ${'x'.repeat(DEFAULT_EVENT_BYTES + 2048)}\n\n`;
    await expect(decode(oversized, 4096)).rejects.toThrow(RangeError);
  });
  it('finds a separator split across two slices', async () => {
    const frames = await decode('event: gap\r\ndata: {"dropped":1}\r\n\r\n'.repeat(3), 5);
    expect(frames).toHaveLength(3);
  });
});
