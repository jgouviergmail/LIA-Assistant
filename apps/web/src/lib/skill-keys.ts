/**
 * The keys a person types for a skill, or for a plugin's skills (ADR-327
 * amendment 2026-12-04) — the wire shapes and the few decisions the screen takes
 * before it asks the server.
 *
 * A key is WRITE-ONLY: the form sends it once and no answer ever carries it back
 * (a listing shows its last characters at most). The rules of a name, a host and
 * a header are the SERVER's — they are the egress proxy's rules — so this module
 * re-implements none of them: it only says what a person can see for themselves
 * (a field left empty, a value outside the published bounds, an address pasted
 * where a bare host is wanted) and translates the server's own refusals.
 */
import { ApiError } from '@/lib/api-client';
import { CAPABILITY_DISABLED, getApiCommandErrorCode } from '@/lib/api-error';
import { z } from '@/lib/zod';

/** One stored key, as its owner reads it — everything but the key. */
export interface SkillKey {
  name: string;
  host: string;
  header_name: string;
  /** The key's last characters, or '' when it is too short to show any. */
  value_hint: string;
  updated_at: string;
}

/** `GET /skills/{id}/keys` and `GET /plugins/{id}/keys`. */
export interface SkillKeysListing {
  keys: SkillKey[];
  /** How many keys the scope may keep; 0: the instance keeps none. */
  max_keys: number;
  name_max_chars: number;
  value_min_chars: number;
  value_max_chars: number;
  default_header: string;
  /** False: a key is kept, and nothing carries it on this instance now. */
  network_available: boolean;
}

/** What the form sends under the name the route carries. */
export interface SkillKeyWrite {
  value: string;
  host: string;
  header_name: string;
}

/** Whose keys: one skill's, or one plugin's (read by every skill it installed). */
export interface SkillKeyScope {
  kind: 'skill' | 'plugin';
  id: string;
}

export interface SkillKeyForm {
  name: string;
  value: string;
  host: string;
  header_name: string;
}

export type SkillKeyField = keyof SkillKeyForm;

/** A field the person must correct, and why — the key of its sentence. */
export interface SkillKeyProblem {
  field: SkillKeyField;
  reason: string;
}

/** The route of a scope's keys: the list, never a value. */
export function skillKeysPath(scope: SkillKeyScope): string {
  return scope.kind === 'skill' ? `/skills/${scope.id}/keys` : `/plugins/${scope.id}/keys`;
}

/**
 * The route of ONE key of a scope — kept (`PUT`, the skills' act) or forgotten.
 *
 * Spelled whole, never built on the list's route: the guard that ties every
 * caller of a route a capability closes to that capability's door reads the
 * paths a module spells (`capability-callers.guard.test.ts`), and a path glued
 * to a variable is one it cannot read.
 */
export function skillKeyPath(scope: SkillKeyScope, name: string): string {
  const key = encodeURIComponent(name);
  return scope.kind === 'skill'
    ? `/skills/${scope.id}/keys/${key}`
    : `/plugins/${scope.id}/keys/${key}`;
}

export function blankSkillKeyForm(defaultHeader: string): SkillKeyForm {
  return { name: '', value: '', host: '', header_name: defaultHeader };
}

/**
 * What a person can see is wrong before any request, first field first.
 * Never a second copy of the server's rules: a name, a host or a header the
 * proxy would refuse is refused by the server, which says why.
 */
export function skillKeyProblem(
  form: SkillKeyForm,
  bounds: Pick<SkillKeysListing, 'value_min_chars' | 'value_max_chars'>
): SkillKeyProblem | null {
  if (!form.name.trim()) return { field: 'name', reason: 'empty' };
  const value = form.value.trim();
  if (!value) return { field: 'value', reason: 'empty' };
  if (value.length < bounds.value_min_chars) return { field: 'value', reason: 'too_short' };
  if (value.length > bounds.value_max_chars) return { field: 'value', reason: 'too_long' };
  const host = form.host.trim();
  if (!host) return { field: 'host', reason: 'empty' };
  // An address pasted whole is the common slip: the host alone is wanted.
  if (/[/:\s]/.test(host)) return { field: 'host', reason: 'malformed' };
  if (!form.header_name.trim()) return { field: 'header_name', reason: 'empty' };
  return null;
}

/** The fields a refusal may name. */
const REFUSED_FIELDS = [
  'name',
  'value',
  'host',
  'header_name',
] as const satisfies readonly SkillKeyField[];

/** The body of a structured refusal (`raise_structured_validation_error`): its type, its facts. */
const refusalBody = z.object({
  detail: z.object({
    type: z.string(),
    ctx: z.object({ max_keys: z.number().int().optional() }).optional(),
  }),
});

/** What the server refused of a key: a field to correct, the cap, or the act closed. */
export type SkillKeyRefusal = SkillKeyProblem | { limit: number } | { disabled: true };

/**
 * What the server refused, read from the `type` it names (`skill_key_<field>_<reason>`,
 * `skill_keys_limit_reached`, `skill_keys_disabled`) or from the guard of a switched-off
 * capability — `null` for a failure it did not name (the form then says it could not save).
 */
export function skillKeyRefusal(error: unknown): SkillKeyRefusal | null {
  if (!(error instanceof ApiError)) return null;
  // The skills' switch closes the act of keeping a key, never the keys already kept.
  if (getApiCommandErrorCode(error) === CAPABILITY_DISABLED) return { disabled: true };
  const body = refusalBody.safeParse(error.data);
  if (!body.success) return null;
  const { type, ctx } = body.data.detail;
  if (type === 'skill_keys_disabled') return { disabled: true };
  if (type === 'skill_keys_limit_reached') return { limit: ctx?.max_keys ?? 0 };
  for (const field of REFUSED_FIELDS) {
    const prefix = `skill_key_${field}_`;
    if (type.startsWith(prefix) && type.length > prefix.length) {
      return { field, reason: type.slice(prefix.length) };
    }
  }
  return null;
}

/** Whether a name already holds a key in the scope: saving it REPLACES that key. */
export function replacesAKey(listing: SkillKeysListing, name: string): boolean {
  const typed = name.trim();
  return listing.keys.some(key => key.name === typed);
}

/** Whether one more name may be kept (a known name is replaced whatever the count). */
export function canKeepAnother(listing: SkillKeysListing): boolean {
  return listing.keys.length < listing.max_keys;
}
