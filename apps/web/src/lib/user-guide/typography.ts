import type { Language } from '@/i18n/settings';

/**
 * Keep on one line what is read in one go: an hour, a temperature, and in French
 * a sign with the word it follows.
 *
 * French sets a space before « : ; ? ! » and inside its quotes. Written as plain
 * spaces in the texts, so that anybody can edit them, they become unbreakable
 * here: in a narrow card, neither a question mark nor the minutes of an hour
 * start a line of their own.
 */
export function typeset(lng: Language, text: string): string {
  const measures = text
    .replace(/(\d) (?=(?:h|Uhr|am|pm|°C)(?![\p{L}\d]))/gu, '$1\u00a0')
    .replace(/(\d\u00a0h) (?=\d)/g, '$1\u00a0');
  if (lng !== 'fr') return measures;
  return measures.replace(/ (?=[:;?!»])/g, '\u00a0').replace(/« /g, '«\u00a0');
}
