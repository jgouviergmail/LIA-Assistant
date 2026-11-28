'use client';
import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { GameKind } from '../game-catalogue';
import type { GameMove, GameView } from '../game-protocol';
import { useBoardFocus } from './board-focus';
import { winningCells } from './board-insight';
import type { TextTranslator } from '@/i18n/types';

export interface GameBoardProps {
  lng: Language;
  game: GameView;
  blocked: boolean;
  changed?: readonly number[];
  isCurrent(): boolean;
  onMove(move: GameMove): void;
}
type GameText = TextTranslator;
export function pieceLabel(t: GameText, kind: GameKind, value: number): string {
  return t(
    value === 0 ? 'world.arcade.empty' : `world.arcade.games.${kind}.${value === 1 ? 'one' : 'two'}`
  );
}
export function GameMark({
  kind,
  value,
  changed = false,
  winning = false,
}: {
  kind: GameKind;
  value: number;
  changed?: boolean;
  winning?: boolean;
}) {
  if (!value) return null;
  return (
    <span
      aria-hidden="true"
      data-world-piece={value}
      data-changed={changed || undefined}
      data-winning={winning || undefined}
      className={`arcade-piece arcade-piece--${kind} arcade-piece--${value}`}
    />
  );
}
/** The piece a move would place, shown faintly under the pointer or the focus. Decoration only. */
export function GameGhost({ kind, value }: { kind: GameKind; value: number }) {
  return (
    <span
      aria-hidden="true"
      data-world-ghost={value}
      className={`arcade-piece arcade-piece--${kind} arcade-piece--${value} arcade-ghost`}
    />
  );
}
/**
 * The cells of the line that won. The server alone names a winner: a line the board
 * merely shows is never lit, nor one that is not the winner's.
 */
export function wonCells(game: GameView): ReadonlySet<number> {
  if (game.phase !== 'finished' || game.winner === null) return new Set();
  const board = game.position.board;
  return new Set(
    winningCells(game.position.game, board).filter(cell => board[cell] === game.winner)
  );
}
export function GameCellGrid({
  lng,
  game,
  blocked,
  isCurrent,
  onMove,
  changed = [],
}: GameBoardProps) {
  const { t } = useTranslation(lng);
  const kind = game.position.game;
  const columns = kind === 'tic_tac_toe' ? 3 : 8;
  const focus = useBoardFocus(game.position.board.length, columns, isCurrent);
  if (kind === 'four_in_row') return null;
  const legal = new Set(
    game.legal_moves.flatMap(move =>
      move.game !== 'four_in_row' && move.cell !== null ? [move.cell] : []
    )
  );
  const won = wonCells(game);
  return (
    <div className="arcade-table">
      <div
        role="grid"
        aria-label={t(`world.arcade.games.${kind}.title`)}
        aria-rowcount={columns}
        aria-colcount={columns}
        aria-busy={blocked}
        className={`arcade-grid arcade-grid--${kind} arcade-stage overflow-hidden`}
        data-won={won.size > 0 || undefined}
        style={{ minWidth: columns * 32 + 2 }}
      >
        {Array.from({ length: columns }, (_, row) => (
          <div
            role="row"
            aria-rowindex={row + 1}
            key={row}
            className="grid"
            style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
          >
            {Array.from({ length: columns }, (_, column) => {
              const index = row * columns + column;
              const value = game.position.board[index];
              const enabled = !blocked && legal.has(index);
              return (
                <Button
                  key={index}
                  type="button"
                  variant="ghost"
                  role="gridcell"
                  aria-colindex={column + 1}
                  ref={node => {
                    focus.nodes.current[index] = node;
                  }}
                  tabIndex={focus.focused === index ? 0 : -1}
                  aria-label={t('world.arcade.cell', {
                    row: row + 1,
                    column: column + 1,
                    piece: pieceLabel(t, kind, value),
                  })}
                  aria-disabled={!enabled}
                  data-world-game-cell={index}
                  data-winning={won.has(index) || undefined}
                  className="arcade-cell aspect-square h-auto min-h-8 min-w-8 rounded-none p-0 aria-disabled:cursor-default"
                  onFocus={() => focus.setFocused(index)}
                  onKeyDown={event => focus.keyDown(event, index)}
                  onClick={() => {
                    if (enabled && isCurrent()) onMove({ game: kind, cell: index });
                  }}
                >
                  <GameMark
                    key={`${value}-${changed.includes(index) ? game.revision : 'still'}`}
                    kind={kind}
                    value={value}
                    changed={changed.includes(index)}
                    winning={won.has(index)}
                  />
                  {!value && enabled && (
                    <>
                      <span aria-hidden="true" className="arcade-legal" />
                      <GameGhost kind={kind} value={game.your_number} />
                    </>
                  )}
                </Button>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
