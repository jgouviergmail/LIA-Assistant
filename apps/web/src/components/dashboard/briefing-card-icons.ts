/**
 * One icon per briefing card — the single mapping (owner rule 2026-08-05:
 * a title never goes without an icon).
 *
 * Exhaustive BY TYPE: `Record<BriefingSection, …>` makes the compiler refuse
 * a new card without its icon (the boot-time-completeness doctrine, enforced
 * at build time instead). The icons mirror what each card component renders
 * in its own header — this table is what the settings list (and any future
 * card chrome) reads, so the two can never drift.
 */

import type { LucideIcon } from '@/lib/icons';
import {
  Bell,
  Cake,
  Calendar,
  Clapperboard,
  CloudSun,
  FileText,
  Heart,
  ListTodo,
  Mail,
  MessageSquare,
  Newspaper,
  Sparkles,
  SquareKanban,
} from '@/lib/icons';

import type { BriefingSection } from '@/types/briefing';

export const BRIEFING_CARD_ICONS: Record<BriefingSection, LucideIcon> = {
  weather: CloudSun,
  agenda: Calendar,
  mails: Mail,
  birthdays: Cake,
  reminders: Bell,
  health: Heart,
  sms: MessageSquare,
  for_you: Sparkles,
  tasks: ListTodo,
  documents: FileText,
  // The workboard's own glyph: its header destination, its page, its hub section.
  workboard: SquareKanban,
  // The Media section's own glyph, as in the header and the settings.
  media: Clapperboard,
  news: Newspaper,
};
