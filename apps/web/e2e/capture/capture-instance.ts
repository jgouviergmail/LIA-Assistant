/**
 * The ONE instance the public captures show.
 *
 * Three campaigns photograph LIA (public, proof, extended), and a gallery whose header gains or
 * loses a destination from one picture to the next, or whose settings list a section in one
 * shot and not in the next, reads as three products. Every campaign serves these routes (the
 * proof campaign derives from the public one, the extended from the proof): every switch a
 * scene of the gallery shows is on in all of them, so no picture contradicts another. A switch
 * no scene shows stays at the base fixture's value, so a capture never asks a door nobody
 * mocked.
 */
import type { AppConfig } from '../../src/types/app-config';
import type { RadioPreferences } from '../../src/lib/radio/types';
import type { MockRoute } from '../fixtures/api-mock';
import { appConfig } from '../fixtures/app-config';
import { smsScreenshotRoutes } from './sms-screenshot-data';

type Features = AppConfig['features'];
type Capabilities = NonNullable<AppConfig['capabilities']>;

const INSTANCE_FEATURES = {
  // The header's destinations and controls: v6.0.0 as the production template ships it, plus
  // the two spaces the template leaves to the operator and v6.0.0 presents (Media, languages).
  workbench_enabled: true,
  sms_enabled: true,
  meetings_enabled: true,
  workboard_enabled: true,
  rag_spaces_enabled: true,
  writing_enabled: true,
  world_enabled: true,
  media_enabled: true,
  theatre_enabled: true,
  language_quarter_enabled: true,
  radio_enabled: true,
  // What the scenes show inside the pages: approvals in the chat, the Tools' « Ask LIA » and
  // inbox analysis, a space following a mail label, the settings' and the hub's sections.
  tool_approval_enabled: true,
  tool_assists_enabled: true,
  mail_analysis_enabled: true,
  rag_spaces_mail_sync_enabled: true,
  skills_enabled: true,
  journals_enabled: true,
  habits_enabled: true,
  heartbeat_enabled: true,
  peers_enabled: true,
  weather_alerts_enabled: true,
} satisfies Partial<Features>;

/**
 * The effective verdicts the server publishes beside its switches. Sending SMS has no switch
 * of its own in `features`: its verdict alone offers « New SMS ».
 */
const INSTANCE_CAPABILITIES: Capabilities = {
  workbench: { enabled: true, family: 'work' },
  tool_assists: { enabled: true, family: 'work' },
  writing: { enabled: true, family: 'work' },
  skills: { enabled: true, family: 'knowledge' },
  sms: { enabled: true, family: 'knowledge' },
  sms_sending: { enabled: true, family: 'knowledge' },
  media: { enabled: true, family: 'media' },
  radio: { enabled: true, family: 'media' },
};

/** The radio's settings the header's control and the home read: the station keeps its name. */
const RADIO_PREFERENCES: RadioPreferences = {
  frequencies: {},
  disabled_sources: [],
  disabled_feeds: [],
  voices: {},
  verification: null,
  timer_minutes: null,
  public_mode: false,
  personality_id: null,
  station_name: 'Alex’s demo radio',
};

/** The instance's configuration and the doors its header reads on every page. */
export function captureInstanceRoutes(): MockRoute[] {
  const config: AppConfig = {
    ...appConfig,
    features: { ...appConfig.features, ...INSTANCE_FEATURES },
    capabilities: INSTANCE_CAPABILITIES,
  };
  return [
    { url: '**/api/v1/config', json: config },
    // The header's recorder: no meeting is being recorded.
    { url: '**/api/v1/meetings/active', json: null, status: 204 },
    { url: '**/api/v1/radio/preferences', json: RADIO_PREFERENCES },
    ...smsScreenshotRoutes(),
  ];
}
