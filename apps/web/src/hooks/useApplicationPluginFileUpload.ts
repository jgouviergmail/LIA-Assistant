'use client';

import {
  useApplicationFileUpload,
  type FileUploadDefinition,
} from '@/hooks/useApplicationFileUpload';
import {
  pluginFileUploadResultSchema,
  pluginFileUploadSelectionSchema,
  type PluginFileUploadSelection,
} from '@/lib/application-plugin-file-upload';
import { apiEndpointUrl } from '@/lib/api-client';
import { tryReadAnswer } from '@/lib/server-answer';
import type { ApplicationCommandStatus } from '@/types/application-commands';

const uploadPath = (commandId: string) => `/application-commands/${commandId}/plugin-upload`;

const definition: FileUploadDefinition<PluginFileUploadSelection> = {
  operationId: 'plugin_file.upload',
  resource: 'plugins',
  resources: ['plugins', 'skills', 'user_mcp'],
  selection: { part: 'plugin_file_upload', schema: pluginFileUploadSelectionSchema },
  endpoint: commandId => apiEndpointUrl(uploadPath(commandId)),
  accept(value, commandId, selection) {
    const result = tryReadAnswer(pluginFileUploadResultSchema, value, {
      method: 'POST',
      endpoint: uploadPath(commandId),
    });
    if (!result) return null;
    const imported = result.values.plugin_file_upload;
    if (
      selection.previous &&
      (imported.plugin_id !== selection.previous.id || imported.name !== selection.previous.name)
    )
      return null;
    return {
      cacheRefreshPending: result.values.cache_refresh_pending,
      details: result.values,
    };
  },
};

export function useApplicationPluginFileUpload(
  status: ApplicationCommandStatus,
  checkResult: () => Promise<void>
) {
  return useApplicationFileUpload(status, checkResult, definition);
}
