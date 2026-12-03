import type { AppConfig } from '@/hooks/useAppConfig';
import { capabilityEnabled } from '@/lib/capability-state';
import type { WritingSnapshot } from '@/types/writing';

interface WritingConfig {
  features?: { writing_enabled?: boolean; writing_docx_enabled?: boolean };
  capabilities?: AppConfig['capabilities'];
}

export function writingAvailable(config: WritingConfig | null | undefined): boolean {
  return capabilityEnabled(config?.capabilities, 'writing', config?.features?.writing_enabled);
}

/** What Rédaction opens, by name, as its import reads it (`text_files.import_text`). */
const TEXT_EXTENSIONS: readonly string[] = ['.txt', '.md', '.markdown'];
/** Word, where the instance offers it (`writing_docx_enabled`). */
const WORD_EXTENSION = '.docx';

/**
 * The extensions Rédaction opens on this instance: its import's own (a file input's `accept`).
 *
 * @param config - The app configuration, possibly not loaded.
 * @returns Plain text and Markdown, and Word where the instance offers it.
 */
export function writingExtensions(config: WritingConfig | null | undefined): readonly string[] {
  return config?.features?.writing_docx_enabled === true
    ? [...TEXT_EXTENSIONS, WORD_EXTENSION]
    : TEXT_EXTENSIONS;
}

/**
 * Whether Rédaction opens a file of this name — the ONE reading of its formats for every door
 * that offers a copy (a generated file, a space's document, a drive's file; owner request
 * 2026-12-03). The import itself still decides, by the bytes.
 *
 * @param name - The file's name, as its source shows it.
 * @param config - The app configuration, possibly not loaded.
 * @returns True for a name Rédaction's import takes, where Rédaction is offered.
 */
export function writingOpens(name: string, config: WritingConfig | null | undefined): boolean {
  if (!writingAvailable(config)) return false;
  const lower = name.toLowerCase();
  return writingExtensions(config).some(extension => lower.endsWith(extension));
}

/** A Word snapshot must prove its original review status before looking final. */
export function needsWordReview(snapshot: WritingSnapshot): boolean {
  return snapshot.document.format === 'docx' && snapshot.has_native_revisions !== false;
}
