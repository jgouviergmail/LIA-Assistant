/**
 * What each kind of knowledge-space document is called, and how its lost
 * original comes back (ADR-395 §7) — one table per fact, complete by type:
 * the compiler refuses a kind either table forgets, and the API's parity test
 * holds the kinds to the ones the server stores.
 */

import type { RAGDocumentSourceType } from '@/types/rag-spaces';

/** The name of each kind of document, shared by the space and the admin screens. */
export const SOURCE_TYPE_LABEL_KEYS: Readonly<Record<RAGDocumentSourceType, string>> = {
  upload: 'spaces.drive.source_type_upload',
  drive: 'spaces.drive.source_type_drive',
  mail: 'spaces.mail.source_type_mail',
  meeting: 'spaces.meetings.source_type_meeting',
  bookmark: 'spaces.bookmarks.source_type_bookmark',
};

/**
 * What brings a lost original back, said to the document's owner: an upload
 * only they can add again; a synced copy or a rendering, the administrator's
 * restoration (a synced copy is asked again of its source by id — a full sync
 * of the person's own would not reach an old Gmail thread). Never « add it
 * again » for a copy a source manages: it would be a duplicate.
 */
export const ORIGINAL_RECOVERY_KEYS: Readonly<Record<RAGDocumentSourceType, string>> = {
  upload: 'spaces.documents.original_recovery.upload',
  drive: 'spaces.documents.original_recovery.drive',
  mail: 'spaces.documents.original_recovery.mail',
  meeting: 'spaces.documents.original_recovery.meeting',
  bookmark: 'spaces.documents.original_recovery.bookmark',
};

/** Whether a kind read off the wire is one the screens know how to name. */
export function isDocumentSourceType(kind: string): kind is RAGDocumentSourceType {
  return Object.hasOwn(SOURCE_TYPE_LABEL_KEYS, kind);
}
