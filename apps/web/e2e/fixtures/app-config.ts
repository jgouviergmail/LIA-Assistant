import type { AppConfig } from '../../src/types/app-config';

/** Mirrors `AppConfig` (src/hooks/useAppConfig.ts). */
export const appConfig = {
  sse: { heartbeat_interval_seconds: 30 },
  rate_limits: { enabled: false, per_minute: 60, burst: 10 },
  i18n: { supported_languages: ['en', 'fr', 'de', 'es', 'it', 'zh'], default_language: 'en' },
  features: {
    // ADR-276: the board's own gate hides it when this is absent.
    workboard_enabled: true,
    // Telephony's sections, its connector group and the in-call band hide
    // without the flag that mounts its routes (ADR-280).
    telephony_enabled: true,
    tool_approval_enabled: false,
    attachments_enabled: true,
    rag_spaces_enabled: true,
    journals_enabled: true,
    rag_spaces_embedding_model: 'text-embedding-3-small',
  },
  api_version: 'v1',
} satisfies AppConfig;

export function writingConfig(enabled: boolean, word = false): { url: string; json: AppConfig } {
  return {
    url: '**/api/v1/config',
    json: {
      ...appConfig,
      features: { ...appConfig.features, writing_enabled: true, writing_docx_enabled: word },
      capabilities: { writing: { enabled, family: 'work' } },
    },
  };
}
