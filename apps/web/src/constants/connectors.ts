/**
 * Connector Types and Labels
 *
 * Centralized definitions for all third-party connector integrations.
 * This file eliminates duplication between AdminConnectorsSection and UserConnectorsSection.
 *
 * Usage:
 *   import { CONNECTOR_TYPES, CONNECTOR_LABELS, type ConnectorType } from '@/constants/connectors';
 *
 * Migration note:
 *   Previously duplicated in:
 *   - components/settings/AdminConnectorsSection.tsx (lines 16-34)
 *   - components/settings/UserConnectorsSection.tsx (lines 25-33)
 *
 * References:
 *   - ADR-001: Constants Centralization Strategy
 */

// ============================================================================
// CONNECTOR TYPES
// ============================================================================

/**
 * All supported connector types in the platform.
 *
 * When adding a new connector:
 * 1. Add the key to this array
 * 2. Add the label to CONNECTOR_LABELS
 * 3. Add the icon mapping to CONNECTOR_ICONS if applicable
 * 4. Update backend connector models if needed
 */
export const CONNECTOR_TYPES = [
  // Google OAuth connectors
  'google_gmail',
  'google_calendar',
  'google_drive',
  'google_contacts',
  'google_tasks',
  'google_places',
  // LIA's own mailbox (spec 2026-12-23): a Gmail account that is the assistant's
  'google_lia_mailbox',
  // Google API Key connectors (global key, not per-user)
  'google_routes',
  'google_weather',
  'google_environment',
  // Apple iCloud connectors
  'apple_email',
  'apple_calendar',
  'apple_contacts',
  // Microsoft 365 connectors
  'microsoft_outlook',
  'microsoft_calendar',
  'microsoft_contacts',
  'microsoft_tasks',
  'microsoft_onedrive',
  // External API Key connectors
  'wikipedia',
  'perplexity',
  'brave_search',
  // The instance's own web search (lot 18, keyless — ADR-307)
  'searxng',
  'browser',
  // The cinema of the Media section (2026-11-26, keyless — ADR-307)
  'tmdb',
  // A managed platform of personal MCP servers, on the person's own key (ADR-413)
  'composio',
  // Smart Home connectors
  'philips_hue',
  // Telephony connectors (the person's own provider account, agentic outbound
  // calls): one provider phones for an account (ADR-393)
  'elevenlabs_telephony',
  'fishaudio_telephony',
  // Live voice mode (per-user provider key, ADR-299; an additive category)
  'gemini_live',
  'gpt_live',
  'elevenlabs_live',
  'fishaudio_live',
  'simli',
  // Future connectors (not yet implemented)
  'slack',
  'notion',
  'github',
] as const;

/**
 * TypeScript type for connector identifiers.
 * This ensures type safety when working with connector types.
 */
export type ConnectorType = (typeof CONNECTOR_TYPES)[number];

// ============================================================================
// CONNECTOR LABELS
// ============================================================================

/**
 * Human-readable labels for each connector type.
 * Used in UI components for display purposes.
 */
export const CONNECTOR_LABELS: Record<ConnectorType, string> = {
  // Google OAuth connectors
  google_gmail: 'Gmail',
  google_calendar: 'Google Calendar',
  google_drive: 'Google Drive',
  google_contacts: 'Google Contacts',
  google_tasks: 'Google Tasks',
  google_places: 'Google Places',
  google_lia_mailbox: 'Gmail for LIA',
  // Apple iCloud connectors
  apple_email: 'Apple Mail',
  apple_calendar: 'Apple Calendar',
  apple_contacts: 'Apple Contacts',
  // Microsoft 365 connectors
  microsoft_outlook: 'Microsoft Outlook',
  microsoft_calendar: 'Microsoft Calendar',
  microsoft_contacts: 'Microsoft Contacts',
  microsoft_tasks: 'Microsoft To Do',
  microsoft_onedrive: 'OneDrive',
  // Google API Key connectors
  google_routes: 'Google Routes',
  google_weather: 'Google Weather',
  google_environment: 'Google Environment',
  // External API Key connectors
  wikipedia: 'Wikipedia',
  perplexity: 'Perplexity',
  brave_search: 'Brave Search',
  searxng: 'SearXNG',
  browser: 'Browser',
  tmdb: 'TMDB',
  composio: 'MCP Composio',
  // Smart Home connectors
  philips_hue: 'Philips Hue',
  // Telephony connectors
  elevenlabs_telephony: 'ElevenLabs Telephony',
  fishaudio_telephony: 'Fish Audio Telephony',
  // Live voice mode
  gemini_live: 'Live (Gemini)',
  gpt_live: 'Live (OpenAI)',
  elevenlabs_live: 'Live (ElevenLabs)',
  fishaudio_live: 'Live (Fish Audio)',
  simli: 'Simli',
  // Future connectors
  slack: 'Slack',
  notion: 'Notion',
  github: 'GitHub',
};

// ============================================================================
// CONNECTOR CATEGORIES
// ============================================================================

// NOTE: Connector descriptions are now managed via i18n translations.
// See locales/{lng}/translation.json -> admin.connectors.connector_descriptions

/**
 * Connector categories for grouping in UI.
 * Helps organize connectors by their primary function.
 */
export const CONNECTOR_CATEGORIES = {
  google: [
    'google_gmail',
    'google_calendar',
    'google_drive',
    'google_contacts',
    'google_tasks',
    'google_places',
    'google_lia_mailbox',
    'google_routes',
    'google_weather',
    'google_environment',
  ],
  apple: ['apple_email', 'apple_calendar', 'apple_contacts'],
  microsoft: [
    'microsoft_outlook',
    'microsoft_calendar',
    'microsoft_contacts',
    'microsoft_tasks',
    'microsoft_onedrive',
  ],
  external: ['wikipedia', 'perplexity', 'brave_search', 'searxng', 'browser', 'tmdb', 'composio'],
  smart_home: ['philips_hue'],
  telephony: ['elevenlabs_telephony', 'fishaudio_telephony'],
  live: ['gemini_live', 'gpt_live', 'elevenlabs_live', 'fishaudio_live'],
  avatar: ['simli'],
  productivity: ['slack', 'notion'],
  development: ['github'],
} as const;

/**
 * Category labels for UI display
 */
export const CATEGORY_LABELS = {
  google: 'Google Services',
  apple: 'Apple iCloud',
  microsoft: 'Microsoft 365',
  external: 'Services Externes',
  smart_home: 'Smart Home',
  telephony: 'Telephony',
  live: 'Live',
  avatar: 'Avatar',
  productivity: 'Productivité',
  development: 'Développement',
} as const;

// ============================================================================
// CONNECTOR STATUS
// ============================================================================

/**
 * Possible connector states
 */
export const CONNECTOR_STATUS = {
  ACTIVE: 'active',
  INACTIVE: 'inactive',
  ERROR: 'error',
  PENDING: 'pending',
} as const;

export type ConnectorStatus = (typeof CONNECTOR_STATUS)[keyof typeof CONNECTOR_STATUS];

// ============================================================================
// HELPER FUNCTIONS
// ============================================================================

/**
 * Type guard to check if a string is a valid connector type.
 *
 * @param type - String to validate
 * @returns True if type is a valid ConnectorType
 *
 * @example
 * if (isValidConnectorType(userInput)) {
 *   const label = CONNECTOR_LABELS[userInput]; // Type-safe access
 * }
 */
export function isValidConnectorType(type: string): type is ConnectorType {
  return CONNECTOR_TYPES.includes(type as ConnectorType);
}

/**
 * Get the category of a connector.
 *
 * @param connectorType - The connector type
 * @returns The category key or 'other' if not found
 *
 * @example
 * const category = getConnectorCategory('google_gmail'); // 'google'
 */
export function getConnectorCategory(
  connectorType: ConnectorType
): keyof typeof CONNECTOR_CATEGORIES | 'other' {
  for (const [category, types] of Object.entries(CONNECTOR_CATEGORIES)) {
    if ((types as readonly ConnectorType[]).includes(connectorType)) {
      return category as keyof typeof CONNECTOR_CATEGORIES;
    }
  }
  return 'other';
}
