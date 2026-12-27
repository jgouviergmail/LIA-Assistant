/**
 * The demonstrator's nine rules, in the order a visitor must meet them (`showroom.live_invitation
 * .limits.<key>`). « It is a reduced edition » comes first: a visitor who meets a missing feature
 * without being told decides the product is unfinished, and no later sentence takes that back.
 * The first four are the demo page's pictograms (`showroom.access.facts.<key>`), said before its
 * button; all nine are folded just below them, still before the button.
 */

import {
  BatteryLow,
  CalendarClock,
  CalendarX,
  Gauge,
  Link2Off,
  Mail,
  PackageOpen,
  ShieldAlert,
  Timer,
} from '@/lib/icons';

export const DEMO_LIMITS = [
  { key: 'reduced_edition', icon: PackageOpen },
  { key: 'degraded_performance', icon: Timer },
  { key: 'ephemeral', icon: CalendarClock },
  { key: 'no_sensitive_data', icon: ShieldAlert },
  { key: 'no_connectors', icon: Link2Off },
  { key: 'account_quota', icon: Gauge },
  { key: 'daily_capacity', icon: BatteryLow },
  { key: 'availability', icon: CalendarX },
  { key: 'email_required', icon: Mail },
] as const;

/** How many of the rules the pictograms say before the button. */
export const DEMO_FACTS_COUNT = 4;
