/**
 * RAG Spaces TypeScript interfaces.
 *
 * Mirrors backend Pydantic schemas from
 * `apps/api/src/domains/rag_spaces/schemas.py`.
 *
 * Phase: evolution — RAG Spaces (User Knowledge Documents)
 * Created: 2026-03-14
 */

/** Document processing lifecycle status. */
export type RAGDocumentStatus = 'pending' | 'processing' | 'ready' | 'error' | 'reindexing';

/** Display-only criteria; filenames are searched server-side in every document state. */
export interface SpaceListQuery {
  q: string;
  field: 'name' | 'filename';
  sort: 'name' | 'recent' | 'files' | 'active';
}

/** One sync lifecycle for every synced source — Drive folder, Gmail label (ADR-262). */
export type RAGSourceSyncStatus = 'idle' | 'syncing' | 'completed' | 'error';

/** Drive folder sync status (the shared lifecycle, kept for readability). */
export type RAGDriveSyncStatus = RAGSourceSyncStatus;

/** Document source type. */
export type RAGDocumentSourceType = 'upload' | 'drive' | 'meeting' | 'mail' | 'bookmark';

/** Single RAG document within a space. */
export interface RAGDocument {
  id: string;
  original_filename: string;
  file_size: number;
  content_type: string;
  status: RAGDocumentStatus;
  error_message: string | null;
  /** Why the indexing failed — the backend's closed vocabulary (`lib/rag-spaces/document-errors`). */
  error_code: string | null;
  chunk_count: number;
  embedding_model: string | null;
  embedding_tokens: number;
  embedding_cost_eur: number;
  /** Pages (or embedded pictures) read by OCR: the words of a scan or a photo (2026-11-26). */
  ocr_pages?: number;
  /** Pages of pictures left unread: a call failed, an answer was cut, or OCR is off. */
  ocr_unread_pages?: number;
  /** Tokens billed to read the pictures by OCR. */
  ocr_tokens?: number;
  /** Cost in EUR of reading the pictures by OCR. */
  ocr_cost_eur?: number;
  source_type: RAGDocumentSourceType;
  drive_file_id: string | null;
  /** The Gmail thread this document renders, when it came from a label (ADR-262). */
  mail_thread_id?: string | null;
  created_at: string;
  /**
   * Whether the stored original is still there (ADR-395): `false`, the document
   * is still searched but can no longer be downloaded or attached; `null` or
   * absent, the answer did not look.
   */
  original_available?: boolean | null;
}

/** Linked Google Drive folder source. */
export interface RAGDriveSource {
  id: string;
  /** The drive it lives on: a connector type. */
  provider: string;
  folder_id: string;
  folder_name: string;
  sync_status: RAGDriveSyncStatus;
  last_sync_at: string | null;
  file_count: number;
  synced_file_count: number;
  error_message: string | null;
  created_at: string;
}

/** Linked Gmail label source (ADR-262): its threads are documents of the space. */
export interface RAGMailSource {
  id: string;
  label_id: string;
  label_name: string;
  sync_status: RAGSourceSyncStatus;
  last_sync_at: string | null;
  thread_count: number;
  synced_thread_count: number;
  error_message: string | null;
  created_at: string;
}

/** One Gmail label the picker may offer. */
export interface GmailLabel {
  id: string;
  name: string;
}

/** Google Drive folder for browsing. */
export interface DriveFolder {
  id: string;
  name: string;
  mimeType: string;
  modifiedTime: string;
}

/**
 * What one Drive sync would index, counted by the code that indexes (the
 * preflight). Exact for the walk that produced it; `truncated` makes every
 * count a floor. The threshold and the bounds are published because they are
 * enforced.
 */
export interface RAGDrivePreflight {
  total_files: number;
  unsupported: number;
  unchanged: number;
  modified: number;
  new: number;
  over_capacity: number;
  to_index: number;
  folders: number;
  unreadable_folders: number;
  truncated: boolean;
  threshold: number;
  max_files: number;
  max_folders: number;
  requires_confirmation: boolean;
}

/** One document the composer may attach, with the space it lives in. */
export interface AttachableDocument {
  id: string;
  space_id: string;
  space_name: string;
  space_is_active: boolean;
  original_filename: string;
  content_type: string;
  file_size: number;
  created_at: string;
  /** Whether the stored original is still there — `false`: searched, never attachable (ADR-395). */
  original_available: boolean;
}

/** A page of attachable documents and the exact total of the set. */
export interface AttachableDocumentsResponse {
  items: AttachableDocument[];
  total: number;
  limit: number;
  offset: number;
  max_limit: number;
}

/** Response from the Drive folder browse endpoint. */
export interface DriveFolderBrowseResponse {
  files: DriveFolder[];
  nextPageToken: string | null;
}

/** RAG space summary (list view). */
export interface RAGSpace {
  id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  is_favorite: boolean;
  /** Role of a space another domain manages ('meetings', 'bookmarks'); null when the person created it. */
  kind: string | null;
  document_count: number;
  ready_document_count: number;
  total_size: number;
  created_at: string;
  updated_at: string;
}

/** RAG space with embedded documents (detail view). */
export interface RAGSpaceDetail extends RAGSpace {
  documents: RAGDocument[];
  drive_sources: RAGDriveSource[];
  mail_sources: RAGMailSource[];
  /** The drive the account has connected: a folder of another one waits. */
  active_drive: string | null;
}

/** API response for space list endpoint. */
export interface RAGSpaceListResponse {
  spaces: RAGSpace[];
  total: number;
}

/** Payload for creating a space. */
export interface RAGSpaceCreatePayload {
  name: string;
  description?: string;
}

/** Payload for updating a space. */
export interface RAGSpaceUpdatePayload {
  name?: string;
  description?: string;
  is_favorite?: boolean;
}

/** API response for toggle endpoint. */
export interface RAGSpaceToggleResponse {
  id: string;
  is_active: boolean;
}

/** API response for document status polling. */
/** One id a batch left untouched, with the stable reason (ADR-259). */
export interface RAGBatchSkipped {
  id: string;
  code: string;
}

/** What a batch (move, bulk delete) did. */
export interface RAGDocumentBatchResponse {
  done: string[];
  skipped: RAGBatchSkipped[];
}

export interface RAGDocumentIdsRequest {
  ids: string[];
}

export interface RAGDocumentMoveRequest extends RAGDocumentIdsRequest {
  target_space_id: string;
}

export interface RAGDocumentStatusResponse {
  id: string;
  status: RAGDocumentStatus;
  error_message: string | null;
  error_code: string | null;
  chunk_count: number;
}

/** API response for admin reindex. */
export interface RAGReindexResponse {
  message: string;
  total_documents: number;
  model_from: string | null;
  model_to: string;
}

/**
 * What a scan of the personal documents found about their stored originals
 * (ADR-395 §7). Mirrors the API's `LostOriginalsSurveyResponse`.
 */
export interface LostOriginalsSurvey {
  checked: number;
  /** Lost originals per source type; a type with none is absent. */
  lost_by_source: Partial<Record<RAGDocumentSourceType, number>>;
  accounts: number;
  restorable: number;
  left_to_person: number;
  running: boolean;
}

/** What a started restoration will attempt. Mirrors `LostOriginalsRestorationResponse`. */
export interface LostOriginalsRestoration {
  /** Lost originals asked again, by id, of the Drive or Gmail source holding them. */
  from_sources: number;
  /** Renderings (minutes, kept answers) written again from their record. */
  from_records: number;
  left_to_person: number;
}

/** API response for admin reindex status. */
export interface RAGReindexStatusResponse {
  in_progress: boolean;
  model_from: string | null;
  model_to: string | null;
  total_documents: number;
  processed_documents: number;
  failed_documents: number;
  started_at: string | null;
}
