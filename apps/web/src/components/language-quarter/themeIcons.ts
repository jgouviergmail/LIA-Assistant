import {
  Briefcase,
  Building2,
  HeartPulse,
  Hotel,
  House,
  Landmark,
  Music,
  ShoppingBag,
  Signpost,
  TrainFront,
  Users,
  Utensils,
  type LucideIcon,
} from '@/lib/icons';
import type { SituationTheme } from '@/types/language';

/** The icon each theme of the catalogue is drawn with, wherever a situation is shown. */
export const THEME_ICONS: Readonly<Record<SituationTheme, LucideIcon>> = {
  transport: TrainFront,
  food: Utensils,
  shopping: ShoppingBag,
  health: HeartPulse,
  social: Users,
  leisure: Music,
  culture: Landmark,
  accommodation: Hotel,
  services: Building2,
  directions: Signpost,
  housing: House,
  work: Briefcase,
};
