/** Session storage holds opaque identities only, never the request, answer or model words. */
import { sha256 } from '@noble/hashes/sha2.js';
const PREFIX = 'lia_media_ai_gesture:';
const MAX_IDENTITIES = 64;

/** A last-search pointer names its surface, never the person's words. */
export function searchScope(body: object): object {
  return {
    ...('tab' in body ? { tab: body.tab } : {}),
    ...('country' in body ? { country: body.country } : {}),
  };
}

export function canonicalInput(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonicalInput).join(',')}]`;
  if (value !== null && typeof value === 'object') {
    return `{${Object.entries(value)
      .filter(([, item]) => item !== undefined)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([key, item]) => `${JSON.stringify(key)}:${canonicalInput(item)}`)
      .join(',')}}`;
  }
  return JSON.stringify(value) ?? 'null';
}

export async function identityKey(
  account: string,
  operation: string,
  body: object
): Promise<string> {
  const bytes = new TextEncoder().encode(canonicalInput([account, operation, body]));
  return PREFIX + Array.from(sha256(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
}

export function readIdentity(key: string): string | null {
  const raw = sessionStorage.getItem(key);
  if (raw === null) return null;
  try {
    const value: unknown = JSON.parse(raw);
    if (
      value &&
      typeof value === 'object' &&
      'id' in value &&
      typeof value.id === 'string' &&
      /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(value.id)
    )
      return value.id;
  } catch {
    /* Corrupt local identity confers no right to replay a paid operation. */
  }
  throw new Error('Invalid Media request identity');
}

export function keepIdentity(key: string, id: string, settled: boolean): void {
  const keys = Object.keys(sessionStorage).filter(item => item.startsWith(PREFIX));
  if (!keys.includes(key) && keys.length >= MAX_IDENTITIES) {
    const removable = keys.find(item => {
      try {
        const value: unknown = JSON.parse(sessionStorage.getItem(item) ?? 'null');
        return (
          value !== null &&
          typeof value === 'object' &&
          'settled' in value &&
          value.settled === true
        );
      } catch {
        return false;
      }
    });
    if (!removable) throw new Error('Media request identity capacity reached');
    sessionStorage.removeItem(removable);
  }
  sessionStorage.setItem(key, JSON.stringify({ id, settled }));
}
