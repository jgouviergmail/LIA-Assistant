/**
 * The quarter's characters, as the server names them in the practised language: the keeper of
 * each venue and the residents of the square.
 */
import type { QuarterView } from '@/types/language';

/** The name a character goes by; null for nobody, for a stranger, or before the quarter is read. */
export function castName(quarter: QuarterView | undefined, id: string | null): string | null {
  if (!quarter || id === null) return null;
  const cast = [...quarter.venues.map(venue => venue.keeper), ...quarter.residents];
  return cast.find(member => member.id === id)?.name ?? null;
}
