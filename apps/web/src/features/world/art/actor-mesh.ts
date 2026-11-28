/** Small orthographic mesh baked to the existing bounded sprite cache. No WebGL. */
import { actorPoint } from './actor-direction';
import { Painter, shade, type Sprite } from './painter';
import { project } from '../geometry';
interface Vertex {
  x: number;
  y: number;
  z: number;
}
interface Face {
  vertices: Vertex[];
  color: string;
  light: number;
  depth: number;
  details: Face[];
}
/** What adds a box or a face's detail to a mesh: all a kit or an arm needs of it. */
export type MeshBuilder = Pick<ActorMesh, 'box' | 'front'>;
/** A point of a figure's own frame: across it, along the way it faces, and up. */
export type MeshPoint = readonly [x: number, y: number, z: number];
export class ActorMesh {
  private faces: Face[] = [];
  private fronts: { x: number; y: number; z: number; w: number; h: number; face: Face }[] = [];
  constructor(
    private heading: number,
    private lieHeight?: number
  ) {}
  private vertex(x: number, y: number, z: number): Vertex {
    if (this.lieHeight !== undefined)
      return { ...actorPoint({ x, y: 1.5 - z }, this.heading), z: this.lieHeight + y - 0.15 };
    return { ...actorPoint({ x, y }, this.heading), z };
  }
  private face(
    vertices: Vertex[],
    normal: { x: number; y: number; z: number },
    color: string,
    parent?: Face
  ): Face | null {
    if (this.lieHeight !== undefined) normal = { x: normal.x, y: -normal.z, z: normal.y };
    const angle = (this.heading * Math.PI) / 4 - Math.PI / 2;
    const nx = normal.x * Math.cos(angle) - normal.y * Math.sin(angle);
    const ny = normal.x * Math.sin(angle) + normal.y * Math.cos(angle);
    if (nx + ny + normal.z <= 1e-7) return null;
    // A box's faces look straight up or straight out; a slope takes from both, as it leans.
    const length = Math.hypot(nx, ny, normal.z),
      up = normal.z / length,
      side = -20 - (12 * nx - 12 * ny) / length;
    const light = up === 1 ? 13 : up === 0 ? side : Math.round(13 * up + side * (1 - up));
    const depth = vertices.reduce((sum, p) => sum + p.x + p.y + p.z, 0) / vertices.length;
    const face = { vertices, color, light, depth, details: [] };
    if (parent) parent.details.push(face);
    else this.faces.push(face);
    return face;
  }
  box(x: number, y: number, z: number, w: number, d: number, h: number, color: string): void {
    const p = (a: number, b: number, c: number) => this.vertex(a, b, c);
    this.face(
      [p(x, y, z + h), p(x + w, y, z + h), p(x + w, y + d, z + h), p(x, y + d, z + h)],
      { x: 0, y: 0, z: 1 },
      color
    );
    const front = this.face(
      [p(x, y + d, z), p(x + w, y + d, z), p(x + w, y + d, z + h), p(x, y + d, z + h)],
      { x: 0, y: 1, z: 0 },
      color
    );
    if (front) this.fronts.push({ x, y: y + d, z, w, h, face: front });
    this.face(
      [p(x + w, y, z), p(x + w, y + d, z), p(x + w, y + d, z + h), p(x + w, y, z + h)],
      { x: 1, y: 0, z: 0 },
      color
    );
    this.face(
      [p(x, y, z), p(x + w, y, z), p(x + w, y, z + h), p(x, y, z + h)],
      { x: 0, y: -1, z: 0 },
      color
    );
    this.face(
      [p(x, y, z), p(x, y + d, z), p(x, y + d, z + h), p(x, y, z + h)],
      { x: -1, y: 0, z: 0 },
      color
    );
  }
  /**
   * A sloping panel, a canopy's or a roof's, seen from its upper side: a polygon of the figure's
   * frame whose outward side is the one that looks up.
   */
  slope(points: readonly MeshPoint[], color: string): void {
    // Newell's normal of the polygon, turned to look up.
    let nx = 0,
      ny = 0,
      nz = 0;
    for (let i = 0; i < points.length; i++) {
      const [x1, y1, z1] = points[i],
        [x2, y2, z2] = points[(i + 1) % points.length];
      nx += (y1 - y2) * (z1 + z2);
      ny += (z1 - z2) * (x1 + x2);
      nz += (x1 - x2) * (y1 + y2);
    }
    const sign = nz < 0 ? -1 : 1;
    this.face(
      points.map(([x, y, z]) => this.vertex(x, y, z)),
      { x: nx * sign, y: ny * sign, z: nz * sign },
      color
    );
  }
  front(x: number, y: number, z: number, w: number, h: number, color: string): void {
    // Coplanar facial/clothing details belong to their surface, so face sorting
    // cannot paint the skin over an eye or put a collar over a foreground arm.
    const surface = this.fronts
      .filter(
        p =>
          Math.abs(p.y - y) < 0.04 &&
          x >= p.x - 0.001 &&
          x + w <= p.x + p.w + 0.001 &&
          z >= p.z - 0.001 &&
          z + h <= p.z + p.h + 0.001
      )
      .sort((a, b) => Math.abs(a.y - y) - Math.abs(b.y - y))[0];
    if (surface)
      this.face(
        [
          this.vertex(x, y, z),
          this.vertex(x + w, y, z),
          this.vertex(x + w, y, z + h),
          this.vertex(x, y, z + h),
        ],
        { x: 0, y: 1, z: 0 },
        color,
        surface.face
      );
  }
  /**
   * Bake the mesh. A `tight` sprite is cut to what the mesh covers, a hair of transparency round
   * it, so that nothing needs reading back to trim it: a readback stalls a GPU canvas.
   */
  sprite(ratio: number, tight = false): Sprite {
    const frame = tight ? this.bounds() : undefined;
    const painter = new Painter(1, 1, 2.6, ratio, undefined, 0, undefined, 0, frame);
    // View rays have direction (1,1,1) under this world's 2:1 projection.
    this.faces.sort((a, b) => a.depth - b.depth);
    for (const face of this.faces) {
      painter.polygon(
        face.vertices.map(p => project(p, p.z)),
        shade(face.color, face.light)
      );
      for (const detail of face.details)
        painter.polygon(
          detail.vertices.map(p => project(p, p.z)),
          shade(detail.color, detail.light)
        );
    }
    const sprite = painter.sprite();
    return { ...sprite, anchorY: sprite.anchorY + 16 };
  }
  /** The frame of everything the mesh paints, in the painter's units, with a margin of two. */
  private bounds(): Omit<Sprite, 'canvas'> {
    let left = Infinity,
      right = -Infinity,
      top = Infinity,
      bottom = -Infinity;
    const take = (face: Face) => {
      for (const vertex of face.vertices) {
        const point = project(vertex, vertex.z);
        left = Math.min(left, point.x);
        right = Math.max(right, point.x);
        top = Math.min(top, point.y);
        bottom = Math.max(bottom, point.y);
      }
    };
    for (const face of this.faces) {
      take(face);
      face.details.forEach(take);
    }
    if (!Number.isFinite(left)) return { width: 1, height: 1, anchorX: 0, anchorY: 0 };
    const margin = 2;
    return {
      width: Math.ceil(right - left + margin * 2),
      height: Math.ceil(bottom - top + margin * 2),
      anchorX: margin - left,
      anchorY: margin - top,
    };
  }
}
