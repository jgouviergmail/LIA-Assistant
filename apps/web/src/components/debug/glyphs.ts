/** The panel's glyphs: one per kind of fact and one per group of a step's details. */
import {
  Activity,
  Cpu,
  Database,
  Fingerprint,
  Info,
  LogIn,
  LogOut,
  Split,
  TriangleAlert,
  Wrench,
  type LucideIcon,
} from '@/lib/icons';
import type { ObservationEvent } from './contract';
import type { FactGroup } from './journey';

export const KIND_ICONS: Record<ObservationEvent['kind'], LucideIcon> = {
  invocation: Activity,
  node: Split,
  tool: Wrench,
  llm: Cpu,
  extraction: Database,
  snapshot: Database,
  summary: Info,
  gap: TriangleAlert,
};

export const GROUP_ICONS: Record<FactGroup, LucideIcon> = {
  inputs: LogIn,
  choices: Split,
  outputs: LogOut,
  model: Cpu,
  facts: Info,
  technical: Fingerprint,
};
