import type { GameView } from '../game-protocol';
import type { TextTranslator } from '@/i18n/types';
type GameText = TextTranslator;
/** A named opponent's alias, or null for the computer, which has sentences of its own. */
function opponentAlias(game: GameView, number: number, t: GameText): string | null {
  if (game.computer) return null;
  return (
    game.players.find(player => player.number === number)?.alias ?? t('world.arcade.other_player')
  );
}
function finishedStatus(game: GameView, t: GameText): string {
  if (game.winner !== null) {
    if (game.winner === game.your_number) return t('world.arcade.won');
    const player = opponentAlias(game, game.winner, t);
    return player === null
      ? t('world.arcade.computer_won')
      : t('world.arcade.other_won', { player });
  }
  return t('world.arcade.ended.' + (game.reason ?? 'unavailable'));
}
export function gameStatus(game: GameView, t: GameText): string {
  if (game.phase === 'finished') return finishedStatus(game, t);
  if (game.needs_rejoin) return t('world.arcade.resume_hint');
  if (game.paused) return t('world.arcade.paused');
  if (game.phase === 'waiting') return t('world.arcade.waiting');
  if (game.position.turn === game.your_number) return t('world.arcade.your_turn');
  const player = opponentAlias(game, game.position.turn, t);
  return player === null
    ? t('world.arcade.computer_turn')
    : t('world.arcade.other_turn', { player });
}
export type GameOutcome = 'won' | 'lost' | 'draw' | 'ended';
/** How a finished round ended for the person looking at it; null while it is played. */
export function gameOutcome(game: GameView): GameOutcome | null {
  if (game.phase !== 'finished') return null;
  if (game.winner !== null) return game.winner === game.your_number ? 'won' : 'lost';
  return game.reason === 'draw' ? 'draw' : 'ended';
}
/** Whether the board waits for the person looking at it, and nothing holds the round. */
export function isYourTurn(game: GameView): boolean {
  return (
    (game.phase === 'playing_human' || game.phase === 'playing_computer') &&
    !game.needs_rejoin &&
    !game.paused &&
    game.position.turn === game.your_number
  );
}
/** The instant the visible countdown runs to: a reconnection window first, then the round's own. */
export function clockDeadline(game: GameView): number {
  return game.reconnect_until ?? (game.phase === 'waiting' ? game.expires_at : game.turn_until);
}
