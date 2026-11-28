/**
 * What a batch delete of private records answered (ADR-259): every record is
 * either deleted or skipped with the stable code of its own single delete's
 * refusal (`not_found` or `delete_failed` when that refusal named none).
 */
export interface BulkErasure {
  deleted: string[];
  skipped: { id: string; code: string }[];
}
