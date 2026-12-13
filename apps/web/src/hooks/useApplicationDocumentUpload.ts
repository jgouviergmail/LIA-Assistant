'use client';

import {
  useApplicationFileUpload,
  type FileUploadDefinition,
} from '@/hooks/useApplicationFileUpload';
import {
  documentUploadResultSchema,
  documentUploadSelectionSchema,
  type DocumentUploadSelection,
} from '@/lib/application-document-upload';
import { tryReadAnswer } from '@/lib/server-answer';
import type { ApplicationCommandStatus } from '@/types/application-commands';

const definition: FileUploadDefinition<DocumentUploadSelection> = {
  operationId: 'knowledge_document.upload',
  resource: 'spaces',
  selection: { part: 'document_to_upload', schema: documentUploadSelectionSchema },
  // Keep the bounded same-origin RAG proxy for large multipart uploads and dev TLS.
  endpoint: (commandId, selection) =>
    `/api/rag-upload/${selection.space.id}?application_command=${commandId}`,
  accept(value, commandId, selection) {
    // The proxy relays the API's own answer: a refusal is said under the API's route.
    const result = tryReadAnswer(documentUploadResultSchema, value, {
      method: 'POST',
      endpoint: `/application-commands/${commandId}/document-upload`,
    });
    return result &&
      result.values.document_id === commandId &&
      result.values.space_id === selection.space.id
      ? { cacheRefreshPending: false }
      : null;
  },
};

export function useApplicationDocumentUpload(
  status: ApplicationCommandStatus,
  checkResult: () => Promise<void>
) {
  return useApplicationFileUpload(status, checkResult, definition);
}
