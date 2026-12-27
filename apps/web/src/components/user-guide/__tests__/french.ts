/** The guide as a French reader gets it: these tests read the labels that ship. */

import { createInstance } from 'i18next';

import translation from '../../../../locales/fr/translation.json';

const french = createInstance();
await french.init({
  lng: 'fr',
  resources: { fr: { translation } },
  interpolation: { escapeValue: false },
});

export const { t } = french;

/** Stands for the hook of `@/i18n/client`. */
export function useTranslation() {
  return { t, i18n: french };
}
