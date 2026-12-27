/**
 * How far BIP's front comes towards the viewer, in hundredths of a unit: a row every tenth of a
 * unit from the ground, a number every tenth of a unit from his middle, `null` beside him. The
 * scenes are written around him, and another body is compared to this without his model being
 * read. `bip-front.test.ts` holds it to the model.
 */
export const BIP_FRONT: {
  readonly step: number;
  readonly rows: readonly (readonly (number | null)[])[];
} = {
  step: 0.1,
  rows: [
    [null, null, null, null, null, null, null, null, null, null, null, null, null],
    [null, null, null, null, null, null, null, null, null, null, null, null, null],
    [null, null, null, null, null, null, null, null, null, null, null, null, null],
    [null, null, null, null, null, null, null, null, null, null, null, null, null],
    [33, 32, 29, 22, null, null, null, null, null, null, null, null, null],
    [41, 41, 39, 35, 26, null, null, null, null, null, null, null, null],
    [44, 44, 42, 38, 32, 16, null, null, null, null, null, null, null],
    [53, 53, 53, 53, 52, 49, 43, 26, null, null, null, null, null],
    [64, 64, 64, 63, 63, 62, 60, 57, 47, null, null, null, null],
    [65, 65, 64, 64, 63, 63, 62, 61, 57, 40, null, null, null],
    [66, 66, 65, 65, 64, 63, 62, 61, 60, 49, 25, null, null],
    [67, 67, 66, 66, 65, 64, 63, 62, 61, 53, 39, null, null],
    [68, 67, 67, 66, 66, 65, 63, 62, 61, 54, 46, 24, null],
    [68, 68, 67, 67, 66, 65, 63, 62, 61, 54, 48, 29, null],
    [68, 68, 67, 66, 66, 65, 63, 62, 61, 54, 45, 24, null],
    [67, 67, 67, 66, 65, 64, 63, 62, 61, 54, 39, null, null],
    [66, 66, 66, 65, 65, 64, 63, 62, 60, 52, 26, null, null],
    [65, 65, 65, 65, 64, 63, 62, 61, 59, 47, null, null, null],
    [64, 64, 64, 64, 63, 62, 62, 60, 55, 37, null, null, null],
    [63, 63, 63, 62, 62, 60, 59, 55, 46, null, null, null, null],
    [59, 59, 59, 58, 56, 54, 49, 40, null, null, null, null, null],
    [44, 44, 43, 41, 39, 34, 21, null, null, null, null, null, null],
    [null, null, null, null, null, null, null, null, null, null, null, null, null],
  ],
};
