/**
 * Every public capture of the extended campaign, declared: its frame, its theme, the share of the
 * screen it must fill and the flagship elements it exists to show (`shot-quality.ts` checks them).
 *
 * A threshold here is a measurement, never a wish: `minFill` is set from the measured fill of a
 * reviewed capture, below the value that reads as a full page and above the one that read as empty.
 */
import type { ShotSpec, ShotTarget } from './shot-quality';

const desktop = (height: number, mustShow: ShotTarget[] = [], minFill = 0): ShotSpec => ({
  width: 1440,
  height,
  theme: 'light',
  minFill,
  mustShow,
  companion: 'xl',
});

const phone = (mustShow: ShotTarget[] = [], minFill = 0): ShotSpec => ({
  width: 390,
  height: 844,
  theme: 'light',
  minFill,
  mustShow,
  companion: 'md',
});

const wide = (height: number, mustShow: ShotTarget[] = [], minFill = 0): ShotSpec => ({
  width: 1600,
  height,
  theme: 'light',
  minFill,
  mustShow,
  companion: 'xl',
});

export const SHOT_SPECS: Record<string, ShotSpec> = {
  // The proof campaign (`landing-proof.ts`): chat answers with native cards, and four pages.
  dossier: wide(1600, [
    { text: 'Atlas launch review · today at 10:00' },
    { text: 'What each source says' },
  ]),
  approval: wide(1100, [{ text: 'Draft · to Studio North' }]),
  knowledge: wide(1100),
  skill: wide(1100),
  memory: wide(1100),
  administration: wide(1100),
  relations: wide(1700),
  meetings: wide(1100),
  radio: wide(1100),
  places: wide(1400, [{ text: 'Near Place Bellecour' }]),
  maps: { ...wide(1100), width: 1100 },
  routes: { ...wide(1300), width: 1100 },
  // The public campaign (`public-screenshots.ts`): the dashboard, the chat, the settings.
  homepage: wide(1100),
  'dashboard-wide': wide(1500),
  'dashboard-narrow': phone(),
  chat: wide(1600, [{ text: 'Monday 12 October · Lyon' }, { text: 'The course of your day' }]),
  'chat-selection': wide(1600, [{ role: 'toolbar', name: 'Ask LIA about this text' }]),
  'chat-debug-panel': wide(1600),
  'chat-interactive-skills': wide(1200),
  'settings-preferences': wide(1100),
  'settings-features': wide(1100),
  'settings-administration': wide(1100),
  'settings-features-memory': wide(1100),
  'settings-features-psyche': wide(1100),
  'settings-administration-oneclick': wide(1100),
  'settings-administration-llm': wide(1100),
  faq: wide(1100),
  psyche: desktop(1100),
  'psyche-evolution': desktop(950),
  'memory-library': desktop(1100),
  portrait: desktop(1180, [{ text: 'How LIA sees you' }, { text: 'Make uncertainty useful' }]),
  'routine-studio': desktop(1440),
  'routine-week': desktop(1100),
  workboard: desktop(900),
  'workboard-dossier': desktop(1100),
  'knowledge-library': desktop(820),
  'meeting-transcript': desktop(1100),
  'meeting-templates': desktop(1100),
  connections: desktop(1100),
  'skills-library': desktop(1100),
  'model-routing': desktop(1100),
  consumption: desktop(820, [
    { text: 'What LIA achieved' },
    { role: 'table', name: 'Consumption' },
  ]),
  'avatar-picker': desktop(1300),
  'meetings-list': desktop(1300),
  tools: desktop(1100),
  'tools-search': desktop(1100, [
    { role: 'dialog', name: 'Search across your tools' },
    { text: 'Supplier proposal.pdf' },
    { text: 'Noa Demo' },
  ]),
  'tools-mail-ask': desktop(1100, [{ role: 'menu' }]),
  'tools-mail-assist': desktop(1100),
  'tools-mail-analysis': desktop(1100, [
    { text: 'Studio North' },
    { text: 'Lunch with Sam' },
    { text: 'Being analysed' },
  ]),
  'tools-mail-analysis-classify': desktop(1100, [
    { role: 'dialog', name: 'Class this e-mail' },
    { role: 'switch', name: 'Always for Shopmania' },
  ]),
  'tools-mail-analysis-phone': phone([{ text: 'Studio North' }, { text: 'Morgan Demo' }]),
  'tools-calendar': desktop(1100, [{ role: 'menu' }]),
  'tools-tasks': desktop(1100, [{ role: 'menu' }]),
  'tools-contacts': desktop(1100, [{ role: 'menu' }]),
  'tools-files': desktop(1100, [{ role: 'menu' }]),
  'tools-lights': desktop(1100, [{ role: 'menu' }]),
  'dashboard-actions': desktop(1100),
  writing: desktop(1100),
  media: desktop(1100, [{ text: 'The Long Way Home' }, { text: 'Homes by the Sea' }]),
  'media-cinema': desktop(1100, [{ text: 'The Quiet Orchard' }, { text: 'Paper Kites' }]),
  theatre: desktop(1100),
  'language-quarter': desktop(1100),
  focus: desktop(1100),
  'weather-page': desktop(1250, [
    { text: 'Thunderstorm warning' },
    { text: 'Hour by hour' },
    { text: 'Lyon' },
  ]),
  health: desktop(1100),
  habits: desktop(1350, [
    { role: 'img', name: 'Hourly activity distribution (00-23)' },
    { text: '9 days in a row' },
  ]),
  registers: desktop(1100, [{ text: 'Supplier delivery — updated schedule' }]),
  peers: desktop(1100, [{ text: 'Camille Demo' }, { text: 'Lou Demo' }]),
  'weather-alerts': desktop(1450, [
    { text: 'Thunder before the bike ride' },
    { text: 'Thunderstorm warning: hail and strong gusts possible this afternoon' },
  ]),
  sms: desktop(1100, [
    { text: 'Happy birthday Sam! See you at ten' },
    { text: 'Reply YES to confirm' },
  ]),
  notifications: desktop(1100, [
    { text: 'Proactive notifications' },
    { text: 'Studio North moved' },
  ]),
};
