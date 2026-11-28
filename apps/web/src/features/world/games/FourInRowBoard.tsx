'use client';
import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import { GameGhost, GameMark, pieceLabel, wonCells, type GameBoardProps } from './GameBoard';
import { useBoardFocus } from './board-focus';
import { FOUR_COLUMNS, FOUR_ROWS, landingCell } from './board-insight';

/**
 * The column IS the control: each of the seven buttons covers its whole column, so a
 * move is one click where the piece will fall. Under the pointer or the keyboard
 * focus, the piece waits above the column and the cell it would land in is ringed:
 * the sheet reads both from the button's own state, so they can never disagree.
 */
export function FourInRowBoard({
  lng,
  game,
  blocked,
  isCurrent,
  onMove,
  changed = [],
}: GameBoardProps) {
  const { t } = useTranslation(lng);
  const focus = useBoardFocus(FOUR_COLUMNS, FOUR_COLUMNS, isCurrent);
  if (game.position.game !== 'four_in_row') return null;
  const board = game.position.board;
  const open = new Set(
    blocked
      ? []
      : game.legal_moves.flatMap(move => (move.game === 'four_in_row' ? [move.column] : []))
  );
  // Which column a cell would receive a piece from, for the columns that may be played.
  const landings = new Map<number, number>();
  for (const column of open) {
    const cell = landingCell(board, column);
    if (cell !== null) landings.set(cell, column);
  }
  const won = wonCells(game);
  return (
    <div className="arcade-table">
      <div
        className="arcade-stage arcade-stage--four"
        data-won={won.size > 0 || undefined}
        style={{ minWidth: 224 }}
      >
        <div aria-hidden="true" className="arcade-tray" />
        <table className="arcade-four w-full table-fixed">
          <caption className="sr-only">{t('world.arcade.board')}</caption>
          <thead className="sr-only">
            <tr>
              {Array.from({ length: FOUR_COLUMNS }, (_, column) => (
                <th key={column} scope="col">
                  {t('world.arcade.column', { column: column + 1 })}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: FOUR_ROWS }, (_, row) => (
              <tr key={row}>
                {Array.from({ length: FOUR_COLUMNS }, (_, column) => {
                  const index = row * FOUR_COLUMNS + column;
                  const value = board[index];
                  return (
                    <td
                      key={column}
                      className="p-0"
                      aria-label={t('world.arcade.cell', {
                        row: row + 1,
                        column: column + 1,
                        piece: pieceLabel(t, 'four_in_row', value),
                      })}
                    >
                      <div
                        className="arcade-hole flex aspect-square min-h-8 items-center justify-center"
                        data-landing={landings.get(index)}
                      >
                        <GameMark
                          key={`${value}-${changed.includes(index) ? game.revision : 'still'}`}
                          kind="four_in_row"
                          value={value}
                          changed={changed.includes(index)}
                          winning={won.has(index)}
                        />
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        <div role="toolbar" aria-label={t('world.arcade.choose_column')} className="arcade-columns">
          {Array.from({ length: FOUR_COLUMNS }, (_, column) => (
            <Button
              key={column}
              type="button"
              variant="ghost"
              ref={node => {
                focus.nodes.current[column] = node;
              }}
              tabIndex={focus.focused === column ? 0 : -1}
              aria-label={t('world.arcade.column', { column: column + 1 })}
              aria-disabled={!open.has(column)}
              data-world-game-column={column}
              className="arcade-column h-full min-h-11 w-full items-start rounded-md p-0 aria-disabled:cursor-default"
              onFocus={() => focus.setFocused(column)}
              onKeyDown={event => focus.keyDown(event, column)}
              onClick={() => {
                if (open.has(column) && isCurrent()) onMove({ game: 'four_in_row', column });
              }}
            >
              {open.has(column) && <GameGhost kind="four_in_row" value={game.your_number} />}
            </Button>
          ))}
        </div>
      </div>
    </div>
  );
}
