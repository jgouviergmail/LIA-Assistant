/**
 * Section token → lucide icon, for surfaces that show a section without
 * mounting it (the master-detail rail, the overview cards).
 *
 * Each icon is the ONE the component itself passes to `<SettingsSection>` —
 * held to that by `__tests__/settings-section-icons.test.ts`, which reads the
 * identifier out of every component's source and resolves its lucide alias.
 * Completeness is the `Record` type: a new token fails to compile until it has
 * an icon here.
 *
 * Every section carries its OWN glyph, with exactly one deliberate exception:
 * `user-consumption-export` and `admin-consumption-export` share
 * `FileSpreadsheet`, because they share one component that branches on `mode`.
 * Giving them separate glyphs would mean writing `icon={MAP[mode]}`, which the
 * registry test cannot read — and that test's "exactly one icon per file" rule
 * is worth more than the distinction: the two live in different tabs and never
 * appear on screen together.
 *
 * The other eleven shared glyphs were resolved in the same pass. `Plug` covered
 * four sections; colour cannot separate a repeated shape, so the shape had to
 * change.
 */

import {
  CloudLightning,
  Newspaper,
  ALargeSmall,
  Activity,
  AudioLines,
  Bell,
  Blocks,
  BookOpen,
  BookUser,
  Boxes,
  Brain,
  Bug,
  Cable,
  CalendarClock,
  Clapperboard,
  ClipboardList,
  Coins,
  Compass,
  Cpu,
  DollarSign,
  DownloadCloud,
  Drama,
  Eye,
  Feather,
  FileSpreadsheet,
  FileText,
  Fingerprint,
  FolderOpen,
  Gauge,
  Globe,
  Handshake,
  HeartPulse,
  Image as ImageIcon,
  Languages,
  LayoutDashboard,
  LayoutGrid,
  Library,
  LibraryBig,
  ListTodo,
  MapPin,
  Megaphone,
  MessageCircle,
  MessageSquareText,
  MessagesSquare,
  Mic,
  MicVocal,
  Microscope,
  MonitorSmartphone,
  Palette,
  PhoneCall,
  Pin,
  Plug,
  Puzzle,
  Radar,
  RadioSet,
  Receipt,
  Repeat,
  ScanFace,
  ScanSearch,
  Server,
  ServerCog,
  ShieldCheck,
  Signpost,
  SlidersHorizontal,
  Smartphone,
  Sparkles,
  TerminalSquare,
  Type,
  UserCog,
  Users,
  Vibrate,
  Workflow,
} from '@/lib/icons';
import type { LucideIcon } from '@/lib/icons';

import type { SettingsSectionToken } from './settings-sections';

export const SETTINGS_SECTION_ICONS: Readonly<Record<SettingsSectionToken, LucideIcon>> = {
  // ---- Preferences
  language: Languages,
  timezone: Globe,
  location: MapPin,
  theme: Palette,
  font: Type,
  'font-size': ALargeSmall,
  'eyes-style': Eye,
  'display-mode': LayoutGrid,
  'usage-preferences': UserCog,
  haptics: Vibrate,
  'briefing-grid': LayoutDashboard,
  'chat-shortcuts': TerminalSquare,
  'my-shortcuts': Pin,
  notifications: Bell,
  channels: MessageCircle,
  'security-auth': Fingerprint,
  'security-devices': MonitorSmartphone,
  'security-export': DownloadCloud,
  'voice-mode': Mic,
  'live-mode': AudioLines,
  avatar: ScanFace,
  radio: RadioSet,
  media: Clapperboard,
  news: Newspaper,
  'image-generation': ImageIcon,
  documents: FileText,
  'generated-assets': FolderOpen,
  connectors: Plug,
  'telephony-calls': PhoneCall,
  'telephony-identity': Smartphone,
  'admin-mcp-servers': ServerCog,
  'mcp-servers': Server,
  'sandbox-egress': Globe,
  'debug-panel': Bug,

  // ---- Features
  personality: Sparkles,
  psyche: Brain,
  memories: BookUser,
  'writing-style': Feather,
  interests: Compass,
  'open-loops': ListTodo,
  habits: Repeat,
  'peer-connections': Handshake,
  heartbeat: Radar,
  'weather-alerts': CloudLightning,
  'mail-analysis': ScanSearch,
  'proactive-discussions': MessagesSquare,
  'scheduled-actions': CalendarClock,
  reminders: Bell,
  journals: BookOpen,
  'health-metrics': HeartPulse,
  skills: Blocks,
  plugins: Puzzle,
  'rag-spaces': Library,
  meetings: ClipboardList,
  sms: MessageSquareText,
  'user-consumption-export': FileSpreadsheet,

  // ---- Administration
  'admin-users': Users,
  'admin-usage-limits': Gauge,
  'admin-consumption-export': FileSpreadsheet,
  'admin-broadcast': Megaphone,
  'admin-connectors': Cable,
  'admin-llm-pricing': DollarSign,
  'admin-google-api-pricing': Coins,
  'admin-image-pricing': Receipt,
  'admin-llm-config': Cpu,
  'admin-voice-library': MicVocal,
  'admin-jev': Workflow,
  'admin-personalities': Drama,
  'admin-skills': Boxes,
  'rag-spaces-admin': LibraryBig,
  'admin-capabilities': SlidersHorizontal,
  'admin-registers': ShieldCheck,
  'admin-diagnostics': Activity,
  'admin-scheduler': CalendarClock,
  'admin-public-demo-link': Signpost,
  'debug-settings': Microscope,
};
