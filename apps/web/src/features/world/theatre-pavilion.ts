/**
 * Static public pavilion, authored in global coordinates (no house offset).
 *
 * The little theatre stands east of the private studio, in line with it and far enough from it
 * that its walls hide nothing of the studio from the camera. It opens east onto a lane that runs
 * up to the language quarter's plaza: its stage stands against the west wall, its seats look
 * west, its door is in the low east wall. Every piece lying along y is drawn through its own frame
 * (`art/oriented.ts`).
 */
import { furnish, joinWalls } from './house-authoring';
import { plantTree } from './tree-catalogue';
import type { GroundPatch, WorldZone } from './types';

export const THEATRE_ZONE: WorldZone = {
  id: 'theatre',
  x: 74,
  y: 62,
  width: 14,
  height: 16,
  covered: true,
  tone: 'clay',
  arrival: { x: 85.5, y: 70.5 },
};
export const THEATRE_GROUNDS: GroundPatch[] = [
  // The walk from the house leaves the terrace's edge: north along the house to the quarter's
  // gate and on along the town, past the station, to the World's north border; east to the lane
  // that runs from the quarter's plaza down to the theatre's door.
  { x: 66, y: 51, width: 8, height: 4, kind: 'path' },
  { x: 70, y: 6, width: 4, height: 45, kind: 'path' },
  { x: 74, y: 51, width: 14, height: 4, kind: 'path' },
  { x: 88, y: 42, width: 4, height: 36, kind: 'path' },
  { x: 74, y: 62, width: 14, height: 16, kind: 'wood' },
];
export const THEATRE_PROPS = [
  ...joinWalls([
    // The two far walls stand full height and make the room's corner; the two near ones
    // stay low, so that the house is seen into; the door is in the east one.
    { x: 74, y: 62, length: 14, axis: 'x', height: 2.8, tone: 'cream', finish: 'acoustic' },
    { x: 74, y: 63, length: 14, axis: 'y', height: 2.8, tone: 'cream', finish: 'acoustic' },
    { x: 74, y: 77, length: 14, axis: 'x', height: 1.2, tone: 'cream' },
    { x: 87, y: 63, length: 14, axis: 'y', height: 0.65, tone: 'cream', openings: [6, 7, 8] },
  ]),
  ...furnish({ x: 0, y: 0 }, [
    ['theatreStage', 76, 68, 4, 8, 0.35, 'clay', 'theatre-stage', 0, 'theatre'],
    ['theatreCurtain', 75, 68, 0.5, 8, 3, 'clay', undefined, 0],
    // The house: a red carpet up the centre aisle, two blocks of seats facing the stage.
    ['theatreCarpet', 80, 70, 7, 2, 0.02, 'clay', undefined, 0],
    ['theatreSeats', 82, 72, 1, 3, 1.05, 'clay', 'theatre-seats-left-front', 2],
    ['theatreSeats', 84, 72, 1, 3, 1.05, 'clay', 'theatre-seats-left-back', 2],
    ['theatreSeats', 82, 67, 1, 3, 1.05, 'clay', 'theatre-seats-right-front', 2],
    ['theatreSeats', 84, 67, 1, 3, 1.05, 'clay', 'theatre-seats-right-back', 2],
    ['stanchion', 86.3, 72.6, 0.3, 2.2, 1, 'clay', undefined, 0],
    ['stanchion', 86.3, 67.2, 0.3, 2.2, 1, 'clay', undefined, 0],
    // The wings, stage left: what the last company left behind.
    ['costumerack', 76.2, 64.4, 0.6, 2.2, 1.9, 'clay', undefined, 0],
    ['proptrunk', 78.3, 65.6, 0.8, 1.2, 1.1, 'clay', undefined, 0],
    ['spotlight', 80.3, 76.25, 0.5, 0.5, 1.9, 'clay', undefined, 0],
    ['spotlight', 80.3, 66.9, 0.5, 0.5, 1.9, 'clay', undefined, 0],
    ['bench', 81, 64, 1, 3, 1.1, 'sage', 'theatre-coach', 0, 'theatre'],
    ['readingdesk', 83, 64, 1, 2, 1.1, 'sage', 'theatre-reflection', 0, 'theatre'],
    ['theatreSign', 89, 66.5, 0.5, 1.5, 1.8, 'clay', 'theatre-sign', 0, 'theatre'],
    ['planter', 85, 76, 1, 1, 1.2, 'sage'],
    ['planter', 85, 64, 1, 1, 1.2, 'sage'],
    // Flowers either side of the door, on the forecourt.
    ['flowers', 88.2, 67.4, 0.8, 1.4, 0.5, 'violet'],
    ['flowers', 88.2, 73.2, 0.8, 1.4, 0.5, 'clay'],
    // Street lamps down the lane from the quarter's plaza, and either side of the door.
    ['streetLamp', 88.3, 47.3, 0.4, 0.4, 4.2, 'amber'],
    ['streetLamp', 88.3, 57.3, 0.4, 0.4, 4.2, 'amber'],
    ['streetLamp', 88.3, 65.4, 0.4, 0.4, 4.2, 'amber'],
    ['streetLamp', 88.3, 76, 0.4, 0.4, 4.2, 'amber'],
  ]),
  // Two young trees south of it, far enough that their crowns leave the seats in sight.
  plantTree(76.5, 81.5, 'flowering', 'young', 0),
  plantTree(82.5, 81.5, 'maple', 'young', 1),
];
