/**
 * The skills settings as hermetic journeys read them: the application's configuration with the
 * skills' switch on, one item of `GET /skills`, and the routes of the keys a person keeps for a
 * skill or a plugin (ADR-327 amendment 2026-12-04).
 */
import type { MockRoute } from './api-mock';

/** Mirrors `AppConfig` with the skills switch ON. */
export const SKILLS_APP_CONFIG = {
  sse: { heartbeat_interval_seconds: 30 },
  rate_limits: { enabled: false, per_minute: 60, burst: 10 },
  i18n: { supported_languages: ['en', 'fr', 'de', 'es', 'it', 'zh'], default_language: 'en' },
  features: {
    tool_approval_enabled: false,
    attachments_enabled: true,
    rag_spaces_enabled: true,
    rag_spaces_embedding_model: 'text-embedding-3-small',
    journals_enabled: false,
    skills_enabled: true,
    skill_library_enabled: false,
  },
  capabilities: { skills: { enabled: true, family: 'reach' } },
  api_version: 'v1',
};

/** Since when the uses of a skill are counted, in every fixture. */
export const SKILLS_COUNTED = '2026-11-13T09:00:00Z';

/** Mirrors one item of `GET /skills` (skills/router.py::list_skills). */
export function skill(name: string, over: Record<string, unknown> = {}) {
  return {
    name,
    description: `${name} for the journey.`,
    descriptions: null,
    scope: 'user',
    category: null,
    priority: 50,
    always_loaded: false,
    has_scripts: false,
    has_plan_template: false,
    enabled_for_user: true,
    admin_enabled: true,
    dialogue: false,
    outputs: null,
    skill_id: `id-${name}`,
    provenance: 'authored',
    is_third_party: false,
    shared_origin: null,
    shared_with: [],
    use_count: 0,
    last_used_at: null,
    counted_since: SKILLS_COUNTED,
    dormant: false,
    previous_version_at: null,
    ...over,
  };
}

/** Mirrors `GET /skills`. */
export function skillListing(skills: unknown[]) {
  return { skills, total: skills.length, dormant_after_days: 60 };
}

/** Mirrors `SkillKeyView` (skills/keys_schemas.py): a key as its owner reads it, never the key. */
export interface StoredSkillKey {
  name: string;
  host: string;
  header_name: string;
  value_hint: string;
  updated_at: string;
}

/** One write the keys' routes received: what was ASKED of the server. */
export interface SkillKeyCall {
  method: string;
  path: string;
  body: unknown;
}

export interface SkillKeysApi {
  routes: MockRoute[];
  /** Every PUT and DELETE, in order. */
  calls: SkillKeyCall[];
  /** How many times the listing was read. */
  reads: () => number;
}

/** Mirrors `SkillKeyService._hint`: the last characters, when they reveal nothing. */
function hintOf(value: string): string {
  return value.length >= 16 ? value.slice(-4) : '';
}

/**
 * The three routes of one scope's keys (`skills/<id>` or `plugins/<id>`) over an in-page store:
 * a PUT keeps or replaces, a DELETE forgets, and no answer ever carries a key back.
 *
 * @param scope - The scope's path under `/api/v1/`.
 * @param options - `kept`: the keys already stored; `refuse`: the `type` of the structured 422
 *   a PUT under that name meets (`raise_skill_key_invalid`), `null` to keep it; `listing`: what
 *   the listing says beside the keys (the cap, whether a command reaches the network).
 */
export function skillKeysApi(
  scope: string,
  options: {
    kept?: StoredSkillKey[];
    refuse?: (name: string) => string | null;
    listing?: { max_keys?: number; network_available?: boolean };
  } = {}
): SkillKeysApi {
  const stored: StoredSkillKey[] = [...(options.kept ?? [])];
  const calls: SkillKeyCall[] = [];
  let reads = 0;
  const listing = () => ({
    keys: [...stored].sort((a, b) => a.name.localeCompare(b.name)),
    max_keys: 10,
    name_max_chars: 64,
    value_min_chars: 8,
    value_max_chars: 4096,
    default_header: 'Authorization',
    network_available: true,
    ...options.listing,
  });
  const routes: MockRoute[] = [
    {
      url: `**/api/v1/${scope}/keys`,
      method: 'GET',
      handler: async route => {
        reads += 1;
        await route.fulfill({ json: listing() });
      },
    },
    {
      url: `**/api/v1/${scope}/keys/*`,
      handler: async route => {
        const request = route.request();
        const { pathname } = new URL(request.url());
        const name = decodeURIComponent(pathname.slice(pathname.lastIndexOf('/') + 1));
        const at = stored.findIndex(key => key.name === name);
        if (request.method() === 'DELETE') {
          calls.push({ method: 'DELETE', path: pathname, body: null });
          if (at === -1) {
            await route.fulfill({ status: 404, json: { detail: 'Skill key not found' } });
            return;
          }
          stored.splice(at, 1);
          await route.fulfill({ status: 204 });
          return;
        }
        if (request.method() !== 'PUT') {
          await route.fallback();
          return;
        }
        const body = request.postDataJSON() as {
          value: string;
          host: string;
          header_name: string;
        };
        calls.push({ method: 'PUT', path: pathname, body });
        const refused = options.refuse?.(name) ?? null;
        if (refused !== null) {
          await route.fulfill({
            status: 422,
            json: {
              detail: {
                type: refused,
                loc: ['path', 'name'],
                msg: 'The key is not acceptable.',
                input: null,
                ctx: {},
              },
            },
          });
          return;
        }
        const view: StoredSkillKey = {
          name,
          host: body.host,
          header_name: body.header_name,
          value_hint: hintOf(body.value),
          updated_at: '2026-12-04T09:00:00Z',
        };
        if (at === -1) stored.push(view);
        else stored[at] = view;
        await route.fulfill({ json: view });
      },
    },
  ];
  return { routes, calls, reads: () => reads };
}
