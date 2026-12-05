/** Bounded SSE framing; never decode an arbitrary transport chunk into one large string. */
export interface DebugFrame {
  event: string;
  data: string;
}

/** The server's bound on one encoded fact (``DEBUG_OBSERVATION_EVENT_BYTES``). */
export const DEFAULT_EVENT_BYTES = 262_144;
/** Room for the SSE field names, the cursor and the separators around one fact. */
const FRAME_OVERHEAD = 1024;
const SLICE = 4096;

function parse(block: string): DebugFrame | null {
  let event = 'message';
  const data: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice(6).trim();
    if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''));
  }
  return data.length ? { event, data: data.join('\n') } : null;
}

/**
 * Frames of at most ``eventBytes`` (the lease's announced bound) plus their envelope.
 * Bytes are counted as they arrive and the separator is searched once per character:
 * a long frame arriving in many small slices costs linear time.
 */
export async function* debugFrames(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  alive: () => boolean,
  eventBytes: number = DEFAULT_EVENT_BYTES
): AsyncGenerator<DebugFrame> {
  const limit = eventBytes + FRAME_OVERHEAD;
  const decoder = new TextDecoder('utf-8', { fatal: true });
  const encoder = new TextEncoder();
  const separator = /\r?\n\r?\n/g;
  let buffer = '';
  let held = 0;
  let scanned = 0;
  while (alive()) {
    const chunk = await reader.read();
    if (!alive() || chunk.done) return;
    for (let offset = 0; offset < chunk.value.byteLength; offset += SLICE) {
      if (!alive()) return;
      const slice = chunk.value.subarray(offset, offset + SLICE);
      buffer += decoder.decode(slice, { stream: true });
      held += slice.byteLength;
      // A separator may straddle two slices: resume three characters back.
      separator.lastIndex = Math.max(0, scanned - 3);
      let boundary: RegExpExecArray | null;
      while ((boundary = separator.exec(buffer))) {
        const block = buffer.slice(0, boundary.index);
        const size = encoder.encode(block).byteLength;
        if (size > limit) throw new RangeError('Debug frame limit');
        buffer = buffer.slice(boundary.index + boundary[0].length);
        held -= size + boundary[0].length;
        separator.lastIndex = 0;
        const frame = parse(block);
        if (frame) yield frame;
        if (!alive()) return;
      }
      scanned = buffer.length;
      if (held > limit) throw new RangeError('Debug frame limit');
    }
  }
}
