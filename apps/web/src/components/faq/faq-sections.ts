/**
 * FAQ section registry shared by the dashboard FAQ (FAQContent) and the
 * public landing FAQ page: the display order, one icon per section, and the
 * ordered subset of sections exposed to signed-out visitors.
 *
 * Every `faq.sections.<key>` of the locale files must be listed in
 * `FAQ_SECTIONS` and carry an icon: a section translated in six languages but
 * absent from this list renders nowhere (`__tests__/section-registry.test.ts`).
 */

import type { LucideIcon } from '@/lib/icons';
import {
  Activity,
  AppWindow,
  Bell,
  Blocks,
  Brain,
  Calculator,
  BookOpen,
  Bot,
  CalendarClock,
  Clapperboard,
  Cloud,
  CloudSun,
  FileOutput,
  FilePenLine,
  FolderOpen,
  Gauge,
  Globe,
  Handshake,
  HeartPulse,
  HelpCircle,
  ImageIcon,
  Library,
  Mail,
  MailCheck,
  Map,
  MessageSquare,
  Mic,
  Newspaper,
  Package,
  PhoneCall,
  Plug,
  RadioSet,
  Repeat,
  Rows3,
  ScrollText,
  Send,
  Server,
  Settings,
  Shield,
  SlidersHorizontal,
  Smartphone,
  Sparkles,
  Sunrise,
  Users,
  Wrench,
  Zap,
  ClipboardList,
  SquareKanban,
  Drama,
  Languages,
  Timer,
} from '@/lib/icons';

/** Icon per FAQ section key (`faq.sections.<key>` in the locale files). */
export const FAQ_SECTION_ICONS: Record<string, LucideIcon> = {
  getting_started: Zap,
  chat: MessageSquare,
  world: Map,
  media: Clapperboard,
  settings: Settings,
  connectors: Globe,
  workbench: Wrench,
  telephony: PhoneCall,
  peers: Handshake,
  relations: Users,
  tool_examples_services: Mail,
  tool_examples_external: Cloud,
  rappels: Bell,
  interests: Sparkles,
  heartbeat: Activity,
  scheduled_actions: CalendarClock,
  mcp_servers: Plug,
  skills: Blocks,
  plugins: Package,
  sub_agents: Bot,
  rag_spaces: Library,
  meetings: ClipboardList,
  workboard: SquareKanban,
  focus: Timer,
  theatre: Drama,
  language_quarter: Languages,
  voice_mode: Mic,
  image_generation: ImageIcon,
  document_generation: FileOutput,
  writing: FilePenLine,
  interactive_pages: AppWindow,
  journals: BookOpen,
  health_metrics: HeartPulse,
  usage_limits: Gauge,
  privacy: Shield,
  other: HelpCircle,
  today: Sunrise,
  feed: Rows3,
  weather: CloudSun,
  telegram: Send,
  lia_mailbox: MailCheck,
  external_access: Smartphone,
  computed: Calculator,
  habits: Repeat,
  files: FolderOpen,
  radio: RadioSet,
  news: Newspaper,
  psyche: Brain,
  registers: ScrollText,
  administration: SlidersHorizontal,
  self_hosting: Server,
};

/** Every FAQ section, in display order (the dashboard FAQ renders this list). */
export const FAQ_SECTIONS = [
  'getting_started',
  'today',
  'feed',
  'weather',
  'chat',
  'world',
  'media',
  'news',
  'settings',
  'connectors',
  'workbench',
  'telephony',
  'telegram',
  'lia_mailbox',
  'external_access',
  'peers',
  'relations',
  'tool_examples_services',
  'tool_examples_external',
  'computed',
  'rappels',
  'interests',
  'heartbeat',
  'habits',
  'scheduled_actions',
  'workboard',
  'focus',
  'theatre',
  'language_quarter',
  'mcp_servers',
  'skills',
  'plugins',
  'sub_agents',
  'rag_spaces',
  'files',
  'voice_mode',
  'radio',
  'meetings',
  'image_generation',
  'document_generation',
  'writing',
  'interactive_pages',
  'journals',
  'psyche',
  'health_metrics',
  'usage_limits',
  'privacy',
  'registers',
  'administration',
  'self_hosting',
  'other',
] as const;

export type FaqSection = (typeof FAQ_SECTIONS)[number];

/**
 * The anchor of a section, on the public FAQ and in the application's help alike.
 *
 * @param section - A `faq.sections.*` key.
 * @returns The `id` its card carries.
 */
export function faqSectionAnchor(section: FaqSection): string {
  return `faq-${section}`;
}

/**
 * FAQ sections shown to signed-out visitors on /faq, in display order.
 *
 * Selection rationale: the questions a prospect asks BEFORE creating an
 * account — what LIA is (getting_started), its shared world (world), which
 * services it plugs into (connectors), direct service controls (workbench), its boldest differentiators (telephony, voice_mode, radio,
 * image_generation), the trust base (privacy, registers) and how to run it
 * yourself (self_hosting). App-operation sections (settings, usage limits,
 * journals…) stay behind login where they make sense.
 */
export const PUBLIC_FAQ_SECTIONS = [
  'getting_started',
  'world',
  'connectors',
  'workbench',
  'telephony',
  'voice_mode',
  'radio',
  'image_generation',
  'privacy',
  'registers',
  'self_hosting',
] as const;

export type PublicFaqSection = (typeof PUBLIC_FAQ_SECTIONS)[number];
