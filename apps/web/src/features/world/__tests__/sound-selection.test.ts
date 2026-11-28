import { expect, it } from 'vitest';
import { ambientFor } from '../audio/catalogue';
import { NEUTRAL_ATMOSPHERE } from '../atmosphere';
import { WORLD } from '../definition';
import { zoneAt } from '../simulation';
it('gives every indoor room its sound identity and leaves the library silent', () => {
  const sounds = {
    arrival: 'atrium',
    meeting: 'typewriters',
    multimedia: 'arcade',
    phone: 'phone',
    memory: 'children',
    cafeteria: 'cafeteria',
    engineering: 'printers',
    gym: 'gym',
    divination: 'mystic',
    home: 'studio',
    library: null,
    restroom: 'water',
  } as const;
  for (const [zone, sound] of Object.entries(sounds))
    expect(ambientFor(zone, { ...NEUTRAL_ATMOSPHERE, phase: 'night', weather: 'rain' })).toBe(
      sound
    );
});
it('matches outdoor sound to weather and daylight, even on grass outside the named garden', () => {
  const day = { ...NEUTRAL_ATMOSPHERE, phase: 'noon' as const };
  expect(ambientFor('garden', day)).toBe('birds');
  expect(ambientFor('terrace', day)).toBe('terrace');
  expect(ambientFor(null, day)).toBe('birds');
  for (const zone of ['garden', 'terrace', null]) {
    expect(ambientFor(zone, { ...day, weather: 'rain' })).toBe('rain');
    expect(ambientFor(zone, { ...day, phase: 'night' })).toBeNull();
  }
});
it('sounds of the open air on the walk to the quarter, never of the atrium it leaves behind', () => {
  const day = { ...NEUTRAL_ATMOSPHERE, phase: 'noon' as const };
  // The old way to the theatre, between the terrace and the quarter's gate: no named place.
  const walk = { x: 70.5, y: 52.5 };
  expect(zoneAt(WORLD, walk)).toBe('grounds');
  expect(ambientFor(zoneAt(WORLD, walk), day)).toBe('birds');
  expect(ambientFor('grounds', { ...day, weather: 'rain' })).toBe('rain');
  expect(ambientFor('grounds', { ...day, phase: 'night' })).toBeNull();
});
it('fills the quarter with its market by day and lets it fall quiet at night', () => {
  const day = { ...NEUTRAL_ATMOSPHERE, phase: 'morning' as const };
  expect(zoneAt(WORLD, { x: 100.5, y: 54.5 })).toBe('language-quarter');
  expect(ambientFor('language-quarter', day)).toBe('market');
  expect(ambientFor('language-quarter', { ...day, weather: 'rain' })).toBe('rain');
  expect(ambientFor('language-quarter', { ...day, phase: 'night' })).toBeNull();
  // The theatre stands on the square's corner: inside, it is the theatre's own silence.
  expect(zoneAt(WORLD, { x: 80.5, y: 74.5 })).toBe('theatre');
});
