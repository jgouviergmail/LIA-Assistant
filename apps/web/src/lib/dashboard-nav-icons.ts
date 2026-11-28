/** Shared destination illustrations for the desktop rail and the phone's LIA menu. */
import {
  Bell,
  Brain,
  Clapperboard,
  CloudSun,
  Languages,
  Drama,
  FilePenLine,
  ClipboardList,
  HelpCircle,
  HeartPulse,
  LayoutDashboard,
  Library,
  Map,
  MessageSquare,
  MessageSquareText,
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
  chat: MessageSquare,
  // The weather card's own glyph.
  weather: CloudSun,
  tools: Wrench,
  world: Map,
  // The cinema's clapperboard: the guides and the films behind one door.
  media: Clapperboard,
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

/** A group of the row wears its own illustration: the trigger's, and its menu heading's. */
export const NAV_GROUP_ICONS: Readonly<Record<DashboardNavGroupId, LucideIcon>> = {
  personal_growth: Brain,
};
