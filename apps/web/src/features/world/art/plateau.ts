import { project } from '../geometry';
import type { Camera, WorldDefinition } from '../types';
import { leafNoise } from './tree-canopy';
import type { Sprite } from './painter';

const STRIP = 256;
const DEPTH = 86;

/**
 * One repeatable band of the plateau's edge: a turf lip, soil strata, stones and roots.
 * Tints are baked through the band's own alpha, so nothing is ever painted on the void.
 */
export function paintPlateauStrip(tints: readonly string[] = []): Sprite {
  const canvas = document.createElement('canvas');
  canvas.width = STRIP;
  canvas.height = DEPTH;
  const c = canvas.getContext('2d');
  if (!c) throw new Error('Canvas unavailable');
  const soil = c.createLinearGradient(0, 0, 0, DEPTH);
  // Several stops approximate a smooth step: the fade into the void is never an edge.
  for (const [stop, colour] of [
    [0, 'rgba(84,122,62,1)'],
    [0.07, 'rgba(70,104,54,1)'],
    [0.12, 'rgba(122,92,62,1)'],
    [0.3, 'rgba(104,78,56,1)'],
    [0.46, 'rgba(74,58,52,.92)'],
    [0.6, 'rgba(48,42,50,.72)'],
    [0.74, 'rgba(32,34,48,.44)'],
    [0.88, 'rgba(22,30,48,.14)'],
    [1, 'rgba(19,29,48,0)'],
  ] as const)
    soil.addColorStop(stop, colour);
  c.fillStyle = soil;
  c.fillRect(0, 0, STRIP, DEPTH);
  // Strata: thin lighter and darker seams that repeat seamlessly along the band.
  for (let seam = 0; seam < 5; seam++) {
    const y = 14 + seam * 9;
    c.strokeStyle = seam % 2 ? 'rgba(160,128,92,.3)' : 'rgba(52,40,34,.34)';
    c.lineWidth = 1;
    c.beginPath();
    for (let x = 0; x <= STRIP; x += 16) {
      const wave = Math.sin((x / STRIP) * Math.PI * 2 * (2 + (seam % 3))) * 1.6;
      if (x) c.lineTo(x, y + wave);
      else c.moveTo(x, y + wave);
    }
    c.stroke();
  }
  for (let stone = 0; stone < 22; stone++) {
    const x = leafNoise(stone, 5) * (STRIP - 16) + 8,
      y = 14 + leafNoise(stone, 9) * 36;
    const size = 2.5 + leafNoise(stone, 13) * 4.5;
    c.fillStyle = `rgba(150,140,124,${(0.6 - y / 120).toFixed(2)})`;
    c.beginPath();
    c.ellipse(x, y, size, size * 0.62, 0, 0, Math.PI * 2);
    c.fill();
    c.fillStyle = 'rgba(210,200,180,.3)';
    c.beginPath();
    c.ellipse(x - size * 0.25, y - size * 0.2, size * 0.5, size * 0.26, 0, 0, Math.PI * 2);
    c.fill();
  }
  // Roots and hanging grass break the lip.
  c.lineCap = 'round';
  for (let blade = 0; blade < 46; blade++) {
    const x = leafNoise(blade, 21) * STRIP,
      length = 4 + leafNoise(blade, 27) * 8;
    c.strokeStyle = blade % 3 ? '#5f9a4c' : '#7fb35a';
    c.lineWidth = 1.2;
    c.beginPath();
    c.moveTo(x, 1);
    c.quadraticCurveTo(x + 1, length * 0.6, x + (blade % 2 ? 2 : -2), length);
    c.stroke();
  }
  for (let root = 0; root < 5; root++) {
    const x = 20 + root * 50 + leafNoise(root, 33) * 14;
    c.strokeStyle = 'rgba(70,52,40,.8)';
    c.lineWidth = 1.4;
    c.beginPath();
    c.moveTo(x, 9);
    c.bezierCurveTo(x + 4, 20, x - 5, 28, x + 2, 40 + leafNoise(root, 37) * 10);
    c.stroke();
  }
  c.globalCompositeOperation = 'source-atop';
  for (const tint of tints) {
    c.fillStyle = tint;
    c.fillRect(0, 0, STRIP, DEPTH);
  }
  return { canvas, width: STRIP, height: DEPTH, anchorX: 0, anchorY: 0 };
}
/** The south-east face stands in its own shade, like every right-hand face of the scene. */
export const PLATEAU_SHADE = 'rgba(14,22,36,.3)';

/**
 * The two near faces of the plateau, sheared along each edge. Painted before the ground, in
 * scene pixels; the far faces are hidden by the plateau itself.
 */
export function paintPlateauSkirt(
  c: CanvasRenderingContext2D,
  world: WorldDefinition,
  camera: Camera,
  lit: Sprite,
  shaded: Sprite
): void {
  const corner = project({ x: world.width, y: world.height });
  const halfWidth = camera.width / (2 * camera.zoom),
    halfHeight = camera.height / (2 * camera.zoom);
  // The band of scene rows in view, the band's own depth included above it.
  const top = camera.center.y - halfHeight - DEPTH,
    bottom = camera.center.y + halfHeight;
  const faces = [
    // South-west face: lit, running down to the right.
    { start: project({ x: 0, y: world.height }), length: world.width * 32, slope: 0.5, strip: lit },
    // South-east face: in its own shade, running up to the right.
    { start: corner, length: world.height * 32, slope: -0.5, strip: shaded },
  ];
  for (const face of faces) {
    // A face is a slanted line: what the view shows of it is bounded on both axes.
    const rows = [(top - face.start.y) / face.slope, (bottom - face.start.y) / face.slope];
    const from = Math.max(
        0,
        camera.center.x - halfWidth - face.start.x - STRIP,
        Math.min(...rows) - STRIP
      ),
      to = Math.min(
        face.length,
        camera.center.x + halfWidth - face.start.x + STRIP,
        Math.max(...rows) + STRIP
      );
    if (to <= from) continue;
    c.save();
    c.translate(face.start.x, face.start.y);
    c.transform(1, face.slope, 0, 1, 0, 0);
    c.beginPath();
    c.rect(0, -1, face.length, DEPTH + 1);
    c.clip();
    for (let x = Math.floor(from / STRIP) * STRIP; x < to; x += STRIP)
      c.drawImage(face.strip.canvas, x, -1, STRIP, DEPTH);
    c.restore();
  }
}
