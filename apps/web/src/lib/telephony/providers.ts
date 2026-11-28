/**
 * The telephony providers this application connects (ADR-393): one row per
 * provider — the connector type the API names it by and stores its key as, the
 * brand shown in the wizard, and who sets the post-call webhook.
 *
 * One provider phones for an account: the API holds the category exclusive,
 * and activating one switches the other off. A second provider is one row
 * here and one vendor on the API's telephony seam (a backend guard holds the
 * two lists equal).
 */
export interface TelephonyProviderInfo {
  /** The connector type the key is stored as — the provider's name on the wire. */
  connectorType: string;
  /** The brand, as a product name (never translated). */
  label: string;
  /**
   * Whether the PERSON creates the post-call webhook on the provider's portal
   * and pastes its signing secret here. False where LIA writes the webhook on
   * the agent it creates, with a secret of its own: the wizard then asks for
   * nothing.
   */
  webhookSetByPerson: boolean;
  /**
   * Whether the provider's agent runs its last PUBLISHED version: a change
   * made on its portal reaches a call only once published there.
   */
  publishesVersions: boolean;
}

export const TELEPHONY_PROVIDERS: readonly TelephonyProviderInfo[] = [
  {
    connectorType: 'elevenlabs_telephony',
    label: 'ElevenLabs',
    webhookSetByPerson: true,
    publishesVersions: false,
  },
  {
    connectorType: 'fishaudio_telephony',
    label: 'Fish Audio',
    webhookSetByPerson: false,
    publishesVersions: true,
  },
];

/** The provider the wizard opens on: the first of the list. */
export const DEFAULT_TELEPHONY_PROVIDER: TelephonyProviderInfo = TELEPHONY_PROVIDERS[0];

/** The provider a connector type names, or undefined for any other connector. */
export function telephonyProviderOf(connectorType: string): TelephonyProviderInfo | undefined {
  const wanted = connectorType.toLowerCase();
  return TELEPHONY_PROVIDERS.find(provider => provider.connectorType === wanted);
}

/** Whether a stored connector type (any case) belongs to the telephony category. */
export function isTelephonyConnectorType(connectorType: string): boolean {
  return telephonyProviderOf(connectorType) !== undefined;
}
