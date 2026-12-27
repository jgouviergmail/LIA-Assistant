/**
 * The user guide's pictures: an icon and a small scene per chapter.
 *
 * A scene is DATA, not a drawing: an ordered list of moments, each one a piece
 * of LIA's own interface in miniature. `GuideScene` draws them in the reader's
 * theme, colours and language, so no screenshot ever has to be taken again.
 *
 * Its words come from the chapter's texts: `words` names an entry of its
 * `scene`, and each kind says below how many words it reads. The guard
 * (`__tests__/texts.guard.test.ts`) counts them in the six languages.
 *
 * `Record` types: a new chapter does not compile without its picture.
 */

import {
  BellRing,
  Brain,
  CalendarClock,
  CalendarDays,
  ClipboardList,
  Clapperboard,
  CloudSun,
  Coffee,
  Drama,
  Dumbbell,
  FilePenLine,
  FileText,
  Footprints,
  Handshake,
  Heart,
  Languages,
  Library,
  ListChecks,
  Mail,
  MapPin,
  MessageSquare,
  Mic,
  MonitorSmartphone,
  Newspaper,
  Palette,
  Pencil,
  Puzzle,
  Search,
  Send,
  ShieldCheck,
  Smartphone,
  SquareKanban,
  Sunrise,
  Timer,
  Type,
  Users,
  WandSparkles,
  type LucideIcon,
} from '@/lib/icons';
import type { SettingsSectionToken } from '@/lib/settings-sections';

import type { GuideChapterId, GuideGroupId } from './chapters';

/** One moment of a scene. The count is what its words must hold. */
export type SceneBeat =
  /** What the person writes, LIA answers, or LIA says is done: 1. */
  | { kind: 'ask' | 'answer' | 'done'; words: string }
  /** What LIA is doing, one line per icon: as many as icons. */
  | { kind: 'work'; words: string; icons: readonly LucideIcon[] }
  /** A card of the chat: its title, then its lines: 2 to 4. */
  | { kind: 'card'; words: string; icon: LucideIcon }
  /** The buttons of the approval card, with their real labels: none. */
  | { kind: 'approve' }
  /** A notification: its title and its text: 2. */
  | { kind: 'notice'; words: string; icon: LucideIcon }
  /** Small panels, one per icon, a title and a detail each: twice the icons. */
  | { kind: 'tiles'; words: string; icons: readonly LucideIcon[] }
  /** The hours of a day, a time and a title each, the last one new: even. */
  | { kind: 'agenda'; words: string }
  /** File names: 2 to 4. */
  | { kind: 'files'; words: string }
  /** A page being written: its title, then its lines: 2 to 5. */
  | { kind: 'page'; words: string }
  /** Words spoken aloud, by the person or by LIA: 1. */
  | { kind: 'voice'; words: string; from: 'person' | 'lia' }
  /** Three columns, then the ticket that crosses them: 4. */
  | { kind: 'board'; words: string }
  /** When, and what: 2. */
  | { kind: 'rule'; words: string }
  /** Two people and what goes from one to the other: 3. */
  | { kind: 'people'; words: string }
  /** Settings switched on, under their real titles: none. */
  | { kind: 'switches'; settings: readonly SettingsSectionToken[] };

export type SceneBeatKind = SceneBeat['kind'];

export interface GuideChapterVisual {
  icon: LucideIcon;
  /** At most six moments: a scene plays once, in under five seconds. */
  scene: readonly SceneBeat[];
}

/** The scene that welcomes the reader on the guide's home. */
export const GUIDE_WELCOME_SCENE: readonly SceneBeat[] = [
  { kind: 'ask', words: 'ask' },
  { kind: 'work', words: 'work', icons: [CalendarDays, CloudSun, Mail] },
  { kind: 'answer', words: 'answer' },
];

/** A family's emblem, on the guide's home and in the help page's card. */
export const GUIDE_GROUP_ICONS: Readonly<Record<GuideGroupId, LucideIcon>> = {
  daily: Coffee,
  create: Pencil,
  everywhere: MonitorSmartphone,
  yours: Heart,
};

export const GUIDE_CHAPTER_VISUALS: Readonly<Record<GuideChapterId, GuideChapterVisual>> = {
  chat: {
    icon: MessageSquare,
    scene: [
      { kind: 'ask', words: 'ask' },
      { kind: 'work', words: 'work', icons: [Mail, CalendarDays] },
      { kind: 'answer', words: 'answer' },
      { kind: 'ask', words: 'follow' },
      { kind: 'done', words: 'done' },
    ],
  },
  day: {
    icon: Sunrise,
    scene: [
      { kind: 'answer', words: 'briefing' },
      { kind: 'tiles', words: 'tiles', icons: [CloudSun, CalendarDays, Mail, ListChecks] },
    ],
  },
  mail: {
    icon: Mail,
    scene: [
      { kind: 'ask', words: 'ask' },
      { kind: 'card', words: 'draft', icon: Mail },
      { kind: 'approve' },
      { kind: 'done', words: 'done' },
    ],
  },
  planning: {
    icon: CalendarDays,
    scene: [
      { kind: 'ask', words: 'ask' },
      { kind: 'agenda', words: 'agenda' },
      { kind: 'notice', words: 'reminder', icon: BellRing },
    ],
  },
  people: {
    icon: Users,
    scene: [
      { kind: 'ask', words: 'ask' },
      { kind: 'work', words: 'work', icons: [Users, Mail, CalendarDays] },
      { kind: 'card', words: 'card', icon: Users },
    ],
  },
  outside: {
    icon: Newspaper,
    scene: [
      { kind: 'tiles', words: 'tiles', icons: [CloudSun, Newspaper, Clapperboard, MapPin] },
      { kind: 'ask', words: 'ask' },
      { kind: 'answer', words: 'answer' },
    ],
  },
  documents: {
    icon: Library,
    scene: [
      { kind: 'files', words: 'files' },
      { kind: 'ask', words: 'ask' },
      { kind: 'answer', words: 'answer' },
    ],
  },
  create: {
    icon: WandSparkles,
    scene: [
      { kind: 'ask', words: 'ask' },
      { kind: 'page', words: 'page' },
      { kind: 'files', words: 'files' },
    ],
  },
  meetings: {
    icon: ClipboardList,
    scene: [
      { kind: 'voice', words: 'speech', from: 'person' },
      { kind: 'page', words: 'minutes' },
      { kind: 'done', words: 'done' },
    ],
  },
  workboard: {
    icon: SquareKanban,
    scene: [
      { kind: 'ask', words: 'ask' },
      { kind: 'board', words: 'board' },
      { kind: 'done', words: 'done' },
    ],
  },
  practice: {
    icon: Dumbbell,
    scene: [
      { kind: 'tiles', words: 'tiles', icons: [Timer, Drama, Languages, Footprints] },
      { kind: 'answer', words: 'answer' },
    ],
  },
  voice: {
    icon: Mic,
    scene: [
      { kind: 'voice', words: 'ask', from: 'person' },
      { kind: 'voice', words: 'answer', from: 'lia' },
      { kind: 'done', words: 'done' },
    ],
  },
  proactive: {
    icon: BellRing,
    scene: [
      { kind: 'notice', words: 'morning', icon: CloudSun },
      { kind: 'notice', words: 'noon', icon: CalendarDays },
      { kind: 'notice', words: 'evening', icon: Newspaper },
    ],
  },
  routines: {
    icon: CalendarClock,
    scene: [
      { kind: 'ask', words: 'ask' },
      { kind: 'rule', words: 'rule' },
      { kind: 'notice', words: 'result', icon: CalendarClock },
    ],
  },
  devices: {
    icon: Smartphone,
    scene: [
      { kind: 'tiles', words: 'tiles', icons: [Smartphone, Send, Mic, MessageSquare] },
      { kind: 'ask', words: 'ask' },
      { kind: 'answer', words: 'answer' },
    ],
  },
  together: {
    icon: Handshake,
    scene: [
      { kind: 'ask', words: 'ask' },
      { kind: 'people', words: 'people' },
      { kind: 'done', words: 'done' },
    ],
  },
  extend: {
    icon: Puzzle,
    scene: [
      { kind: 'switches', settings: ['skills', 'plugins', 'mcp-servers'] },
      { kind: 'ask', words: 'ask' },
      { kind: 'answer', words: 'answer' },
    ],
  },
  look: {
    icon: Palette,
    scene: [
      { kind: 'tiles', words: 'tiles', icons: [Drama, Palette, Type, Languages] },
      { kind: 'answer', words: 'answer' },
    ],
  },
  memory: {
    icon: Brain,
    scene: [
      { kind: 'ask', words: 'ask' },
      { kind: 'card', words: 'memory', icon: Brain },
      { kind: 'ask', words: 'later' },
      { kind: 'answer', words: 'answer' },
    ],
  },
  trust: {
    icon: ShieldCheck,
    scene: [
      { kind: 'card', words: 'card', icon: FilePenLine },
      { kind: 'approve' },
      { kind: 'tiles', words: 'tiles', icons: [Search, FileText] },
    ],
  },
};
