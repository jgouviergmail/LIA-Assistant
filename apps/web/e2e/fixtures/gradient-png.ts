/**
 * Pictures built on the spot, never a real poster: a small vertical gradient PNG per
 * picture, encoded with Node's zlib. Shared by the Media journeys and the public capture.
 */
import { deflateSync } from 'node:zlib';

const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

function crc32(buffer: Buffer): number {
  let crc = 0xffffffff;
  for (const byte of buffer) crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

function chunk(type: string, data: Buffer): Buffer {
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, 'ascii'), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, crc]);
}

/** A small vertical gradient from one colour to another. */
export function gradientPng(width: number, height: number, from: number[], to: number[]): Buffer {
  const rows: Buffer[] = [];
  for (let y = 0; y < height; y += 1) {
    const row = Buffer.alloc(1 + width * 3);
    const mix = (i: number) => Math.round(from[i] + ((to[i] - from[i]) * y) / (height - 1));
    for (let x = 0; x < width; x += 1) row.set([mix(0), mix(1), mix(2)], 1 + x * 3);
    rows.push(row);
  }
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header.set([8, 2, 0, 0, 0], 8);
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(Buffer.concat(rows))),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

export const PALETTE: number[][][] = [
  [
    [30, 58, 138],
    [124, 58, 237],
  ],
  [
    [154, 52, 18],
    [234, 179, 8],
  ],
  [
    [6, 95, 70],
    [45, 212, 191],
  ],
  [
    [127, 29, 29],
    [244, 114, 182],
  ],
  [
    [17, 24, 39],
    [100, 116, 139],
  ],
  [
    [88, 28, 135],
    [56, 189, 248],
  ],
];
