/** Shared destination illustrations for the desktop rail and the phone's LIA menu. */
import {
  Bell,
  Clapperboard,
  Newspaper,
  CloudSun,
  Languages,
  Drama,
  Dumbbell,
  FilePenLine,
  Globe,
  ClipboardList,
  HelpCircle,
  HeartPulse,
  LayoutDashboard,
  Library,
  Map,
  MessageSquare,
  MessageSquareText,
  NotebookPen,
  Rows3,
  Settings,
  SquareKanban,
  Timer,
  Users,
  Wrench,
  type LucideIcon,
} from '@/lib/icons';

import type { DashboardDestination, DashboardNavGroupId } from './dashboard-nav';

/** A new destination cannot ship without its illustration on both surfaces. */
export const DESTINATION_ICONS: Readonly<Record<DashboardDestination['segment'], LucideIcon>> = {
  '': LayoutDashboard,
  feed: Rows3,
  chat: MessageSquare,
  // The weather card's own glyph.
  weather: CloudSun,
  tools: Wrench,
  world: Map,
  // The cinema's clapperboard: the guides and the films behind one door.
  media: Clapperboard,
  news: Newspaper,
  relations: Users,
  sms: MessageSquareText,
  meetings: ClipboardList,
  // The board's own glyph, the one its page, its card and its help chapter wear.
  workboard: SquareKanban,
  focus: Timer,
  language: Languages,
  theatre: Drama,
  health: HeartPulse,
  spaces: Library,
  writing: FilePenLine,
  notifications: Bell,
  settings: Settings,
  faq: HelpCircle,
};

/**
 * A group of the row wears its own illustration: the trigger's, and its menu heading's.
 * None repeats a member's: the globe for what is read of the world (weather, Media,
 * News), the notebook being written for what is put on record, the dumbbell for what is
 * practised.
 */
export const NAV_GROUP_ICONS: Readonly<Record<DashboardNavGroupId, LucideIcon>> = {
  inform: Globe,
  document: NotebookPen,
  training: Dumbbell,
};
