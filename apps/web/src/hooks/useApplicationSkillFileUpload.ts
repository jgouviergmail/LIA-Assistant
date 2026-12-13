'use client';

import {
  useApplicationFileUpload,
  type FileUploadDefinition,
} from '@/hooks/useApplicationFileUpload';
import {
  skillFileUploadResultSchema,
  skillFileUploadSelectionSchema,
  type SkillFileUploadSelection,
} from '@/lib/application-skill-file-upload';
import { apiEndpointUrl } from '@/lib/api-client';
import { tryReadAnswer } from '@/lib/server-answer';
import type { ApplicationCommandStatus } from '@/types/application-commands';

const uploadPath = (commandId: string) => `/application-commands/${commandId}/skill-upload`;

const definition: FileUploadDefinition<SkillFileUploadSelection> = {
  operationId: 'skill_file.upload',
  resource: 'skills',
  selection: { part: 'skill_file_upload', schema: skillFileUploadSelectionSchema },
  endpoint: commandId => apiEndpointUrl(uploadPath(commandId)),
  accept(value, commandId, selection) {
    const result = tryReadAnswer(skillFileUploadResultSchema, value, {
      method: 'POST',
      endpoint: uploadPath(commandId),
    });
    if (!result) return null;
    const imported = result.values.skill_file_upload;
    if (
      selection.previous &&
      (imported.skill_id !== selection.previous.skill_id ||
        imported.name !== selection.previous.name)
    )
      return null;
    return { cacheRefreshPending: result.values.cache_refresh_pending };
  },
};

export function useApplicationSkillFileUpload(
  status: ApplicationCommandStatus,
  checkResult: () => Promise<void>
) {
  return useApplicationFileUpload(status, checkResult, definition);
}
