/**
 * The home page's integrations as language-neutral data (owner request 2026-12-13): the
 * best-known services LIA reaches, in three families — its native connectors, the open MCP
 * standard, and Composio's catalogue of more than 2,000 apps (ADR-413). Every word of the
 * section lives in the locales (`landing.integrations.*`); a service's proper name is the same
 * in every language, except the few a vendor names in the reader's language (Google's calendar
 * and contacts), which `localizedNames` spells.
 *
 * A mark is the service's own, served from this application (`public/integrations/v1/`, or
 * `public/mcp-icons/` for the known MCP servers the settings already show), never fetched from
 * a vendor by the page. Where each file comes from — Composio's logo host for the apps of its
 * catalogue, the vendor's own site otherwise — is recorded with its SHA-256 in
 * `public/integrations/v1/manifest.json`; the marks remain their owners' trademarks
 * (NOTICE.md). A service is listed here only when LIA reaches it today: a native connector the
 * backend declares (`ConnectorType`), a server of the known catalogue
 * (`infrastructure/mcp/known_servers.py`), or a toolkit Composio's own catalogue lists.
 */

import type { Language } from '@/i18n/settings';

export const INTEGRATION_FAMILY_IDS = ['native', 'mcp', 'composio'] as const;
export type IntegrationFamilyId = (typeof INTEGRATION_FAMILY_IDS)[number];

export interface IntegrationService {
  /** Stable slug, never shown. */
  id: string;
  /** The proper name, in the vendor's spelling. */
  name: string;
  /** The vendor's own name for the product in a language that names it otherwise. */
  localizedNames?: Partial<Record<Language, string>>;
  /** The mark's public path. */
  mark: string;
  family: IntegrationFamilyId;
  /** Whether the constellation draws it on its family's ring (the cards list every service). */
  orbit: boolean;
}

const MARKS = '/integrations/v1';
const MCP_MARKS = '/mcp-icons';

/** Native connectors: what the backend declares, with the AI providers a person may choose. */
const NATIVE: readonly IntegrationService[] = [
  { id: 'gmail', name: 'Gmail', mark: `${MARKS}/gmail.svg`, family: 'native', orbit: true },
  {
    id: 'google-calendar',
    name: 'Google Calendar',
    localizedNames: { fr: 'Google Agenda', de: 'Google Kalender', zh: 'Google 日历' },
    mark: `${MARKS}/google-calendar.svg`,
    family: 'native',
    orbit: true,
  },
  {
    id: 'google-drive',
    name: 'Google Drive',
    mark: `${MARKS}/google-drive.svg`,
    family: 'native',
    orbit: true,
  },
  {
    id: 'google-contacts',
    name: 'Google Contacts',
    localizedNames: {
      de: 'Google Kontakte',
      es: 'Contactos de Google',
      it: 'Google Contatti',
      zh: 'Google 通讯录',
    },
    mark: `${MARKS}/google-contacts.svg`,
    family: 'native',
    orbit: false,
  },
  {
    id: 'google-tasks',
    name: 'Google Tasks',
    mark: `${MARKS}/google-tasks.svg`,
    family: 'native',
    orbit: false,
  },
  {
    id: 'google-maps',
    name: 'Google Maps',
    mark: `${MARKS}/google-maps.svg`,
    family: 'native',
    orbit: false,
  },
  { id: 'outlook', name: 'Outlook', mark: `${MARKS}/outlook.svg`, family: 'native', orbit: true },
  {
    id: 'onedrive',
    name: 'OneDrive',
    mark: `${MARKS}/onedrive.svg`,
    family: 'native',
    orbit: true,
  },
  {
    id: 'microsoft-todo',
    name: 'Microsoft To Do',
    mark: `${MARKS}/microsoft-todo.svg`,
    family: 'native',
    orbit: false,
  },
  { id: 'icloud', name: 'iCloud', mark: `${MARKS}/icloud.png`, family: 'native', orbit: true },
  {
    id: 'philips-hue',
    name: 'Philips Hue',
    mark: `${MARKS}/philips-hue.svg`,
    family: 'native',
    orbit: true,
  },
  {
    id: 'telegram',
    name: 'Telegram',
    mark: `${MARKS}/telegram.svg`,
    family: 'native',
    orbit: true,
  },
  { id: 'ntfy', name: 'ntfy', mark: `${MARKS}/ntfy.svg`, family: 'native', orbit: false },
  {
    id: 'perplexity',
    name: 'Perplexity',
    mark: `${MARKS}/perplexity.svg`,
    family: 'native',
    orbit: true,
  },
  {
    id: 'brave-search',
    name: 'Brave Search',
    mark: `${MARKS}/brave-search.svg`,
    family: 'native',
    orbit: false,
  },
  {
    id: 'wikipedia',
    name: 'Wikipedia',
    localizedNames: { fr: 'Wikipédia', zh: '维基百科' },
    mark: `${MARKS}/wikipedia.png`,
    family: 'native',
    orbit: false,
  },
  {
    id: 'elevenlabs',
    name: 'ElevenLabs',
    mark: `${MARKS}/elevenlabs.svg`,
    family: 'native',
    orbit: true,
  },
  {
    id: 'fish-audio',
    name: 'Fish Audio',
    mark: `${MARKS}/fish-audio.svg`,
    family: 'native',
    orbit: false,
  },
  { id: 'tmdb', name: 'TMDB', mark: '/media/tmdb-logo.svg', family: 'native', orbit: false },
  { id: 'openai', name: 'OpenAI', mark: `${MARKS}/openai.svg`, family: 'native', orbit: false },
  {
    id: 'anthropic',
    name: 'Anthropic',
    mark: `${MARKS}/anthropic.svg`,
    family: 'native',
    orbit: false,
  },
  {
    id: 'gemini',
    name: 'Google Gemini',
    mark: `${MARKS}/gemini.svg`,
    family: 'native',
    orbit: false,
  },
  {
    id: 'deepseek',
    name: 'DeepSeek',
    mark: `${MARKS}/deepseek.svg`,
    family: 'native',
    orbit: false,
  },
  { id: 'qwen', name: 'Qwen', mark: `${MARKS}/qwen.png`, family: 'native', orbit: false },
  { id: 'ollama', name: 'Ollama', mark: `${MARKS}/ollama.svg`, family: 'native', orbit: false },
];

/** Known MCP servers (the settings' catalogue): their marks already ship with the page. */
const MCP: readonly IntegrationService[] = [
  { id: 'notion', name: 'Notion', mark: `${MCP_MARKS}/notion.png`, family: 'mcp', orbit: true },
  { id: 'github', name: 'GitHub', mark: `${MCP_MARKS}/github.svg`, family: 'mcp', orbit: true },
  { id: 'stripe', name: 'Stripe', mark: `${MCP_MARKS}/stripe.svg`, family: 'mcp', orbit: true },
  { id: 'canva', name: 'Canva', mark: `${MCP_MARKS}/canva.png`, family: 'mcp', orbit: true },
  {
    id: 'airtable',
    name: 'Airtable',
    mark: `${MCP_MARKS}/airtable.png`,
    family: 'mcp',
    orbit: true,
  },
  { id: 'asana', name: 'Asana', mark: `${MCP_MARKS}/asana.png`, family: 'mcp', orbit: true },
  { id: 'linear', name: 'Linear', mark: `${MCP_MARKS}/linear.png`, family: 'mcp', orbit: true },
  { id: 'todoist', name: 'Todoist', mark: `${MCP_MARKS}/todoist.png`, family: 'mcp', orbit: true },
  { id: 'dropbox', name: 'Dropbox', mark: `${MCP_MARKS}/dropbox.svg`, family: 'mcp', orbit: true },
  {
    id: 'calendly',
    name: 'Calendly',
    mark: `${MCP_MARKS}/calendly.svg`,
    family: 'mcp',
    orbit: true,
  },
  {
    id: 'huggingface',
    name: 'Hugging Face',
    mark: `${MCP_MARKS}/huggingface.svg`,
    family: 'mcp',
    orbit: true,
  },
  {
    id: 'alltrails',
    name: 'AllTrails',
    mark: `${MCP_MARKS}/alltrails.png`,
    family: 'mcp',
    orbit: true,
  },
  {
    id: 'wolfram',
    name: 'Wolfram|Alpha',
    mark: `${MCP_MARKS}/wolfram.svg`,
    family: 'mcp',
    orbit: false,
  },
  { id: 'clickup', name: 'ClickUp', mark: `${MCP_MARKS}/clickup.png`, family: 'mcp', orbit: false },
  { id: 'kiwi', name: 'Kiwi.com', mark: `${MCP_MARKS}/kiwi.png`, family: 'mcp', orbit: false },
  { id: 'exa', name: 'Exa', mark: `${MCP_MARKS}/exa.png`, family: 'mcp', orbit: false },
];

/** Apps of Composio's catalogue, each checked on composio.dev/toolkits on 2026-12-13. */
const COMPOSIO: readonly IntegrationService[] = [
  { id: 'slack', name: 'Slack', mark: `${MARKS}/slack.svg`, family: 'composio', orbit: true },
  { id: 'jira', name: 'Jira', mark: `${MARKS}/jira.svg`, family: 'composio', orbit: true },
  { id: 'hubspot', name: 'HubSpot', mark: `${MARKS}/hubspot.svg`, family: 'composio', orbit: true },
  {
    id: 'salesforce',
    name: 'Salesforce',
    mark: `${MARKS}/salesforce.svg`,
    family: 'composio',
    orbit: true,
  },
  { id: 'shopify', name: 'Shopify', mark: `${MARKS}/shopify.svg`, family: 'composio', orbit: true },
  { id: 'figma', name: 'Figma', mark: `${MARKS}/figma.svg`, family: 'composio', orbit: true },
  { id: 'youtube', name: 'YouTube', mark: `${MARKS}/youtube.svg`, family: 'composio', orbit: true },
  { id: 'spotify', name: 'Spotify', mark: `${MARKS}/spotify.svg`, family: 'composio', orbit: true },
  { id: 'discord', name: 'Discord', mark: `${MARKS}/discord.svg`, family: 'composio', orbit: true },
  { id: 'zoom', name: 'Zoom', mark: `${MARKS}/zoom.svg`, family: 'composio', orbit: true },
  { id: 'miro', name: 'Miro', mark: `${MARKS}/miro.svg`, family: 'composio', orbit: true },
  { id: 'trello', name: 'Trello', mark: `${MARKS}/trello.svg`, family: 'composio', orbit: true },
  {
    id: 'confluence',
    name: 'Confluence',
    mark: `${MARKS}/confluence.svg`,
    family: 'composio',
    orbit: true,
  },
  {
    id: 'linkedin',
    name: 'LinkedIn',
    mark: `${MARKS}/linkedin.svg`,
    family: 'composio',
    orbit: true,
  },
  { id: 'zendesk', name: 'Zendesk', mark: `${MARKS}/zendesk.svg`, family: 'composio', orbit: true },
  {
    id: 'microsoft-teams',
    name: 'Microsoft Teams',
    mark: `${MARKS}/microsoft-teams.svg`,
    family: 'composio',
    orbit: true,
  },
  {
    id: 'google-sheets',
    name: 'Google Sheets',
    mark: `${MARKS}/google-sheets.svg`,
    family: 'composio',
    orbit: true,
  },
  {
    id: 'mailchimp',
    name: 'Mailchimp',
    mark: `${MARKS}/mailchimp.svg`,
    family: 'composio',
    orbit: true,
  },
  {
    id: 'google-docs',
    name: 'Google Docs',
    mark: `${MARKS}/google-docs.svg`,
    family: 'composio',
    orbit: false,
  },
  { id: 'x', name: 'X', mark: `${MARKS}/x.svg`, family: 'composio', orbit: false },
  {
    id: 'whatsapp',
    name: 'WhatsApp',
    mark: `${MARKS}/whatsapp.svg`,
    family: 'composio',
    orbit: false,
  },
  {
    id: 'typeform',
    name: 'Typeform',
    mark: `${MARKS}/typeform.svg`,
    family: 'composio',
    orbit: false,
  },
  {
    id: 'monday',
    name: 'monday.com',
    mark: `${MARKS}/monday.svg`,
    family: 'composio',
    orbit: false,
  },
  {
    id: 'supabase',
    name: 'Supabase',
    mark: `${MARKS}/supabase.svg`,
    family: 'composio',
    orbit: false,
  },
  { id: 'vercel', name: 'Vercel', mark: `${MARKS}/vercel.svg`, family: 'composio', orbit: false },
];

export const INTEGRATION_SERVICES: readonly IntegrationService[] = [...NATIVE, ...MCP, ...COMPOSIO];

/** Composio's own mark, beside its family's title. */
export const COMPOSIO_MARK = `${MARKS}/composio.svg`;

/** The open standards LIA speaks, as the section names them (proper names, not translated). */
export const INTEGRATION_STANDARDS = [
  'MCP',
  'MCP Apps',
  'OAuth 2.0',
  'Agent Skills',
  'Agent Plugins',
  'REST',
] as const;

/** The services of one family, in reading order. */
export function servicesOf(family: IntegrationFamilyId): readonly IntegrationService[] {
  return INTEGRATION_SERVICES.filter(service => service.family === family);
}

/** A service's name in the page's language. */
export function serviceName(service: IntegrationService, lng: Language): string {
  return service.localizedNames?.[lng] ?? service.name;
}

/** One ring of the constellation: its family, its size and the period of its trail. */
export interface ConstellationRing {
  family: IntegrationFamilyId;
  /** Diameter, as a share of the stage. */
  diameter: number;
  /** Seconds for the trail to run round the ring once. */
  period: number;
  /** The trail's and the legend dot's colour (a cosmos glow token). */
  glow: string;
  /** The chip's size, as a share of the stage's width (bounded by the sheet). */
  chip: number;
}

export const CONSTELLATION_RINGS: readonly ConstellationRing[] = [
  { family: 'native', diameter: 44, period: 26, glow: 'var(--cosmos-blue)', chip: 9 },
  { family: 'mcp', diameter: 66, period: 38, glow: 'var(--cosmos-violet)', chip: 8 },
  { family: 'composio', diameter: 88, period: 52, glow: 'var(--cosmos-cyan)', chip: 7.5 },
];

export interface ChipPlacement {
  service: IntegrationService;
  /** Centre, in percent of the stage. */
  x: number;
  y: number;
  ring: ConstellationRing;
  /** Phase of the chip's breathing, seconds (negative: already under way). */
  delay: number;
}

/**
 * Where each orbiting service sits: evenly round its family's ring, the first one half a
 * step past the top, every ring turned by its own offset so no two rings line their chips up.
 */
export function chipPlacements(): ChipPlacement[] {
  return CONSTELLATION_RINGS.flatMap((ring, ringIndex) => {
    const orbiting = servicesOf(ring.family).filter(service => service.orbit);
    const step = (2 * Math.PI) / orbiting.length;
    const offset = ringIndex * (step / 3);
    return orbiting.map((service, index) => {
      const angle = -Math.PI / 2 + (index + 0.5) * step + offset;
      const radius = ring.diameter / 2;
      return {
        service,
        x: round(50 + radius * Math.cos(angle)),
        y: round(50 + radius * Math.sin(angle)),
        ring,
        delay: round(-((index * 0.7 + ringIndex * 1.3) % 6)),
      };
    });
  });
}

function round(value: number): number {
  return Math.round(value * 100) / 100;
}
