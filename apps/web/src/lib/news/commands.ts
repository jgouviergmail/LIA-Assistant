import { NEWS_COMMANDS_MAX, NEWS_COMMANDS_STORAGE_KEY } from '@/lib/constants';
import { generateUUID } from '@/lib/utils';
import { isNewsIdentity } from './navigation';

interface StoredCommand {
  owner: string;
  identity: string;
  command: string;
}
function isCommand(value: unknown): value is StoredCommand {
  return (
    typeof value === 'object' &&
    value !== null &&
    'owner' in value &&
    typeof value.owner === 'string' &&
    'identity' in value &&
    typeof value.identity === 'string' &&
    'command' in value &&
    typeof value.command === 'string' &&
    isNewsIdentity(value.command)
  );
}

/** Fail before sending if continuity cannot be recorded. Explicit retries alone replace a key. */
export function newsCommand(owner: string, identity: string, fresh = false): string {
  const raw = sessionStorage.getItem(NEWS_COMMANDS_STORAGE_KEY);
  const parsed: unknown = raw === null ? [] : JSON.parse(raw);
  if (!Array.isArray(parsed) || parsed.length > NEWS_COMMANDS_MAX || !parsed.every(isCommand)) {
    throw new Error('news_command_storage');
  }
  const records = parsed.filter(isCommand);
  const existing = records.find(row => row.owner === owner && row.identity === identity);
  if (existing && !fresh) return existing.command;
  const command = generateUUID();
  const kept = records.filter(row => row.owner === owner && row.identity !== identity);
  const next = [...kept.slice(-(NEWS_COMMANDS_MAX - 1)), { owner, identity, command }];
  sessionStorage.setItem(NEWS_COMMANDS_STORAGE_KEY, JSON.stringify(next));
  return command;
}
