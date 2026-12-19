/**
 * External access (Audio Direct) (spec 2026-12-15 § 5.1): a key of its own lets the person's
 * device hold a Live direct session of their account, as the app does.
 *
 * Mirrors `apps/api/src/domains/external_access/audio_schemas.py`. A key has no level and no
 * option: holding it is the consent, revoking it withdraws it.
 */

/** One Audio Direct key, as the list shows it: never its secret, never its hash. */
export interface ExternalAudioAccessKey {
  id: string;
  label: string;
  /** The key's first characters (`lak_…`), enough to recognize it. */
  prefix: string;
  created_at: string;
  last_used_at: string | null;
}

/** The section's view: the address a device opens its sessions at, and the keys. */
export interface ExternalAudioAccessView {
  /** The Live door, as the server builds it. */
  live_url: string;
  keys: ExternalAudioAccessKey[];
}

/** A key just made or rotated: its secret, shown once. */
export interface IssuedExternalAudioAccessKey {
  key: ExternalAudioAccessKey;
  secret: string;
}
