import { project } from '../geometry';
import { Painter, shade } from './painter';

const IRON = '#314b4e';
const BRASS = '#b99b61';

/** Baked joinery and glazing; the existing shared halo supplies the actual light. */
export function paintLantern(p: Painter): void {
  p.softBox(0.01, 0.01, 0, 0.4, 0.4, 0.08, '#79847b', 0.035);
  p.softBox(0.065, 0.065, 0.08, 0.29, 0.29, 0.07, IRON, 0.025);
  p.box(0.155, 0.155, 0.15, 0.11, 0.11, 0.19, IRON);
  p.box(0.18, 0.18, 0.34, 0.06, 0.06, 1.38, IRON);
  p.panel(0.185, 0.241, 0.36, 0.014, 1.32, '#69827b');
  for (const z of [0.32, 1.51, 1.66])
    p.box(0.153, 0.153, z, 0.114, 0.114, 0.035, z === 1.51 ? BRASS : IRON);
  for (const x of [0.09, 0.3])
    for (const y of [0.09, 0.3]) p.box(x, y, 0.152, 0.025, 0.025, 0.012, BRASS);

  p.softBox(-0.015, -0.015, 1.69, 0.45, 0.45, 0.055, IRON, 0.025);
  const glass = p.decor.light === false ? '#75938d' : p.decor.light ? '#ffeab0' : '#e6ddba';
  p.box(0.035, 0.035, 1.745, 0.35, 0.35, 0.355, glass);
  p.panel(0.064, 0.388, 1.78, 0.055, 0.27, shade(glass, 22));
  p.panel(0.388, 0.072, 1.78, 0.04, 0.27, shade(glass, 10), true);
  // A warm central sleeve and slender metal mullions keep the lantern readable by day.
  p.panel(0.185, 0.39, 1.79, 0.05, 0.23, p.decor.light === false ? '#536d68' : '#f5c875');
  for (const x of [0.01, 0.375])
    for (const y of [0.01, 0.375]) p.box(x, y, 1.73, 0.035, 0.035, 0.39, IRON);
  p.box(0.008, 0.008, 1.81, 0.405, 0.025, 0.025, IRON);
  p.box(0.008, 0.39, 1.81, 0.405, 0.025, 0.025, IRON);
  p.box(0.008, 0.008, 1.81, 0.025, 0.405, 0.025, IRON);
  p.box(0.39, 0.008, 1.81, 0.025, 0.405, 0.025, IRON);

  p.softBox(-0.045, -0.045, 2.1, 0.51, 0.51, 0.045, IRON, 0.025);
  const apex = project({ x: 0.21, y: 0.21 }, 2.29);
  const corners = [
    { x: -0.035, y: -0.035 },
    { x: 0.455, y: -0.035 },
    { x: 0.455, y: 0.455 },
    { x: -0.035, y: 0.455 },
  ];
  for (let i = 0; i < corners.length; i++)
    p.polygon(
      [project(corners[i], 2.145), project(corners[(i + 1) % 4], 2.145), apex],
      shade(IRON, [16, -8, 0, 24][i])
    );
  p.box(0.186, 0.186, 2.285, 0.048, 0.048, 0.045, BRASS);
}
