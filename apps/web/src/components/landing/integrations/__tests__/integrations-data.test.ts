/**
 * Content contract of the home page's integrations section: every service is drawn from a mark
 * this application serves and the manifest records (source and digest), every family holds
 * services, the constellation keeps every chip inside its stage, and the words the section reads
 * exist in the six locales.
 */

import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

import {
  COMPOSIO_MARK,
  CONSTELLATION_RINGS,
  INTEGRATION_FAMILY_IDS,
  INTEGRATION_SERVICES,
  INTEGRATION_STANDARDS,
  chipPlacements,
  serviceName,
  servicesOf,
} from '../integrations-data';

const PUBLIC = path.resolve(__dirname, '../../../../../public');
const MANIFEST = path.join(PUBLIC, 'integrations/v1/manifest.json');
const LANGS = ['en', 'fr', 'de', 'es', 'it', 'zh'] as const;

type Manifest = { marks: Record<string, { file: string; source: string; sha256: string }> };

function readManifest(): Manifest {
  return JSON.parse(readFileSync(MANIFEST, 'utf-8')) as Manifest;
}

function words(lang: (typeof LANGS)[number]): Record<string, unknown> {
  const bundle = JSON.parse(
    readFileSync(
      path.resolve(__dirname, `../../../../../locales/${lang}/translation.json`),
      'utf-8'
    )
  ) as { landing: { integrations: Record<string, unknown> } };
  return bundle.landing.integrations;
}

describe('integrations data', () => {
  it('names every service once', () => {
    const ids = INTEGRATION_SERVICES.map(service => service.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('draws every service from a mark this application serves', () => {
    for (const service of INTEGRATION_SERVICES) {
      expect(existsSync(path.join(PUBLIC, service.mark)), service.mark).toBe(true);
    }
    expect(existsSync(path.join(PUBLIC, COMPOSIO_MARK))).toBe(true);
  });

  it('records where every new mark comes from, and its digest', () => {
    const { marks } = readManifest();
    const listed = new Set(Object.values(marks).map(entry => `/integrations/v1/${entry.file}`));
    const served = INTEGRATION_SERVICES.map(service => service.mark).filter(mark =>
      mark.startsWith('/integrations/v1/')
    );
    for (const mark of [...served, COMPOSIO_MARK]) expect(listed, mark).toContain(mark);
    for (const entry of Object.values(marks)) {
      expect(entry.source).toMatch(/^https:\/\//);
      const body = readFileSync(path.join(PUBLIC, 'integrations/v1', entry.file));
      expect(createHash('sha256').update(body).digest('hex'), entry.file).toBe(entry.sha256);
    }
  });

  it('serves no mark that could run a script if opened on its own', () => {
    for (const entry of Object.values(readManifest().marks)) {
      if (!entry.file.endsWith('.svg')) continue;
      const text = readFileSync(path.join(PUBLIC, 'integrations/v1', entry.file), 'utf-8');
      expect(text.toLowerCase(), entry.file).not.toMatch(
        /<script|javascript:|\son[a-z]+=|<foreignobject/
      );
    }
  });

  it('gives every family services, and an orbit to each', () => {
    for (const family of INTEGRATION_FAMILY_IDS) {
      expect(servicesOf(family).length).toBeGreaterThan(5);
      expect(servicesOf(family).filter(service => service.orbit).length).toBeGreaterThan(0);
    }
    expect(CONSTELLATION_RINGS.map(ring => ring.family)).toEqual([...INTEGRATION_FAMILY_IDS]);
  });

  it('keeps every chip inside its stage', () => {
    const placements = chipPlacements();
    expect(placements).toHaveLength(INTEGRATION_SERVICES.filter(service => service.orbit).length);
    for (const { x, y, ring } of placements) {
      const half = ring.chip / 2;
      expect(x - half).toBeGreaterThanOrEqual(0);
      expect(x + half).toBeLessThanOrEqual(100);
      expect(y - half).toBeGreaterThanOrEqual(0);
      expect(y + half).toBeLessThanOrEqual(100);
    }
  });

  it('spells a vendor’s product in the reader’s language where the vendor does', () => {
    const calendar = INTEGRATION_SERVICES.find(service => service.id === 'google-calendar');
    expect(calendar && serviceName(calendar, 'fr')).toBe('Google Agenda');
    expect(calendar && serviceName(calendar, 'en')).toBe('Google Calendar');
  });

  it('names the open standards it speaks', () => {
    expect(INTEGRATION_STANDARDS).toContain('MCP');
    expect(INTEGRATION_STANDARDS).toContain('OAuth 2.0');
  });

  it.each(LANGS)('has every word of the section in %s', lang => {
    const section = words(lang);
    for (const key of ['title', 'sub', 'standards_label', 'list_label', 'note']) {
      expect(typeof section[key] === 'string' && (section[key] as string).length > 0, key).toBe(
        true
      );
    }
    for (const family of INTEGRATION_FAMILY_IDS) {
      const block = section[family] as Record<string, string>;
      for (const key of ['title', 'legend', 'body'])
        expect(block[key]?.length, `${family}.${key}`).toBeGreaterThan(0);
    }
    expect((section.composio as Record<string, string>).stat_label.length).toBeGreaterThan(0);
    const devices = section.devices as Record<string, string>;
    expect(devices.title.length).toBeGreaterThan(0);
    expect(devices.body.length).toBeGreaterThan(0);
  });
});
