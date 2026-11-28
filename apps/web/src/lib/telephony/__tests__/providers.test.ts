import { describe, expect, it } from 'vitest';

import {
  DEFAULT_TELEPHONY_PROVIDER,
  TELEPHONY_PROVIDERS,
  isTelephonyConnectorType,
  telephonyProviderOf,
} from '../providers';

describe('telephony providers', () => {
  it('names each provider by a connector type of its own', () => {
    const types = TELEPHONY_PROVIDERS.map(provider => provider.connectorType);

    expect(new Set(types).size).toBe(types.length);
    expect(types.every(type => type.endsWith('_telephony'))).toBe(true);
    expect(TELEPHONY_PROVIDERS.every(provider => provider.label.length > 0)).toBe(true);
  });

  it('opens the wizard on the first provider of the list', () => {
    expect(DEFAULT_TELEPHONY_PROVIDER).toBe(TELEPHONY_PROVIDERS[0]);
  });

  it('finds a provider by its stored connector type, whatever the case', () => {
    expect(telephonyProviderOf('FISHAUDIO_TELEPHONY')?.label).toBe('Fish Audio');
    expect(telephonyProviderOf('elevenlabs_telephony')?.label).toBe('ElevenLabs');
    expect(telephonyProviderOf('elevenlabs_live')).toBeUndefined();
  });

  it('tells a telephony connector from every other one', () => {
    for (const provider of TELEPHONY_PROVIDERS) {
      expect(isTelephonyConnectorType(provider.connectorType)).toBe(true);
    }
    // A live voice key of the same brand is another connector, another category.
    expect(isTelephonyConnectorType('fishaudio_live')).toBe(false);
    expect(isTelephonyConnectorType('google_gmail')).toBe(false);
  });

  it('says who sets the post-call webhook, provider by provider', () => {
    // ElevenLabs: a workspace webhook the person creates by hand.
    expect(telephonyProviderOf('elevenlabs_telephony')?.webhookSetByPerson).toBe(true);
    // Fish Audio: LIA writes it on the agent it creates — and that agent runs
    // its last published version.
    const fish = telephonyProviderOf('fishaudio_telephony');
    expect(fish?.webhookSetByPerson).toBe(false);
    expect(fish?.publishesVersions).toBe(true);
  });
});
