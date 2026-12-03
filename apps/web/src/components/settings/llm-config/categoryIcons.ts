/**
 * The illustration each rubric of the LLM configuration wears (owner, 2026-12-01).
 *
 * The rubrics are the API's (`LLM_CATEGORY_LAYOUT`): a rubric this table does not know yet
 * is still drawn, under the section's own icon, never dropped. Where a rubric is a rubric
 * of the header too (« S'informer », « Documenter », « S'entraîner »), it wears the same
 * drawing.
 */
import {
  BellRing,
  Bot,
  Brain,
  Dumbbell,
  FileImage,
  Gavel,
  Globe,
  Map,
  MessagesSquare,
  Mic,
  NotebookPen,
  RadioSet,
  Server,
  Sunrise,
  UserCheck,
  Workflow,
  Wrench,
  type LucideIcon,
} from '@/lib/icons';

export const LLM_CATEGORY_ICONS: Readonly<Record<string, LucideIcon>> = {
  pipeline: Workflow,
  query_response: MessagesSquare,
  domain_agents: Bot,
  hitl: UserCheck,
  memory: Brain,
  proactivity: BellRing,
  briefing: Sunrise,
  tools: Wrench,
  inform: Globe,
  document: NotebookPen,
  training: Dumbbell,
  creation: FileImage,
  voice: Mic,
  radio: RadioSet,
  world: Map,
  platform: Server,
  jev: Gavel,
};
