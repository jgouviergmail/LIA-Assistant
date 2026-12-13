import { describe, expect, it } from 'vitest';
import {
  LOCATION_MAP_MAX_CHARS,
  locationMapPresentation,
  locationMapSchema,
} from '../location-map-data';
import { jsonText, peekAnswer } from '@/lib/server-answer';

/** What the card draws from its attribute, as the door reads it. */
function parseLocationMap(wire: unknown) {
  const read = peekAnswer(locationMapSchema, jsonText(wire, LOCATION_MAP_MAX_CHARS));
  return read.read ? read.data : null;
}

const data = {
  version: 1,
  label: 'Equator',
  address: 'Received address',
  position: { lat: 0, lng: 0 },
};

describe('closed address-map projection', () => {
  it('preserves literal received text and zero coordinates without creating a registry item', () => {
    const parsed = parseLocationMap(
      JSON.stringify({ ...data, label: '<img src=x onerror=alert(1)>' })
    );
    expect(parsed?.label).toBe('<img src=x onerror=alert(1)>');
    expect(parsed?.position).toEqual({ lat: 0, lng: 0 });
    expect(parsed && locationMapPresentation(parsed).places[0]).toEqual({
      ref: 'address',
      label: parsed?.label,
      position: { lat: 0, lng: 0 },
      url: 'https://www.google.com/maps/search/?api=1&query=0,0',
    });
  });
  it.each([NaN, Infinity, 91, -91, '0', true, null])('refuses invalid latitude %s', lat => {
    expect(parseLocationMap(JSON.stringify({ ...data, position: { lat, lng: 0 } }))).toBeNull();
  });
  it.each([
    { ...data, version: 2 },
    { ...data, api_key: 'forged' },
    { ...data, url: 'javascript:alert(1)' },
    { ...data, label: '' },
    { ...data, address: 'x'.repeat(1001) },
    { ...data, position: { lat: 0, lng: 181 } },
  ])('refuses a changed or oversized contract', value => {
    expect(parseLocationMap(JSON.stringify(value))).toBeNull();
  });
  it.each([null, {}, '{', ' '.repeat(16385)])('refuses a malformed wire', wire => {
    expect(parseLocationMap(wire)).toBeNull();
  });
});
