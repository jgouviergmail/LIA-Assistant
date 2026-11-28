import { Activity, useLayoutEffect } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { TicTacToeBoard } from '../games/TicTacToeBoard';
import { FourInRowBoard } from '../games/FourInRowBoard';
import { ReversiBoard } from '../games/ReversiBoard';
import { arcadeFixture } from './fixtures/arcade';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, values?: Record<string, unknown>) =>
      key + (values ? JSON.stringify(values) : ''),
  }),
}));

it('navigates a grid by keyboard, sends one coordinate and never mutates an unconfirmed board', () => {
  const game = arcadeFixture();
  Object.freeze(game.position.board);
  const move = vi.fn();
  let current = true;
  render(
    <TicTacToeBoard lng="fr" game={game} onMove={move} blocked={false} isCurrent={() => current} />
  );
  const cells = screen.getAllByRole('gridcell');
  expect(cells[0]).toHaveFocus();
  fireEvent.keyDown(cells[0], { key: 'ArrowRight' });
  expect(cells[1]).toHaveFocus();
  fireEvent.keyDown(cells[1], { key: 'ArrowDown' });
  expect(cells[4]).toHaveFocus();
  fireEvent.click(cells[4]);
  expect(move).toHaveBeenCalledExactlyOnceWith({ game: 'tic_tac_toe', cell: 4 });
  expect(game.position.board).toEqual(Array(9).fill(0));
  current = false;
  fireEvent.click(cells[5]);
  expect(move).toHaveBeenCalledTimes(1);
});

it('takes the keyboard once and never pulls it back to the first cell on a reveal', () => {
  const game = arcadeFixture();
  const board = (mode: 'visible' | 'hidden') => (
    <Activity mode={mode}>
      <TicTacToeBoard
        lng="fr"
        game={game}
        onMove={vi.fn()}
        blocked={false}
        isCurrent={() => true}
      />
    </Activity>
  );
  const view = render(board('visible'));
  const cells = screen.getAllByRole('gridcell');
  expect(cells[0]).toHaveFocus();
  fireEvent.keyDown(cells[0], { key: 'ArrowDown' });
  fireEvent.keyDown(cells[3], { key: 'ArrowRight' });
  expect(cells[4]).toHaveFocus();
  view.rerender(board('hidden'));
  view.rerender(board('visible'));
  expect(cells[0]).not.toHaveFocus();
  expect(cells[4]).toHaveFocus();
  expect(cells[4]).toHaveAttribute('tabindex', '0');
});

it('keeps illegal and out-of-turn cells readable but refuses activation and held-key repetition', () => {
  const game = arcadeFixture();
  game.legal_moves = [];
  const move = vi.fn();
  render(
    <TicTacToeBoard lng="fr" game={game} onMove={move} blocked={false} isCurrent={() => true} />
  );
  const cells = screen.getAllByRole('gridcell');
  expect(cells[0]).toHaveAttribute('aria-disabled', 'true');
  fireEvent.click(cells[0]);
  expect(move).not.toHaveBeenCalled();
  expect(fireEvent.keyDown(cells[0], { key: 'Enter', repeat: true })).toBe(false);
  fireEvent.keyDown(cells[0], { key: 'End' });
  expect(cells[2]).toHaveFocus();
});

it('offers gravity columns rather than accepting a caller-selected drop row', () => {
  const game = arcadeFixture('four_in_row');
  for (let row = 0; row < 6; row++) game.position.board[row * 7] = row % 2 ? 2 : 1;
  game.legal_moves = game.legal_moves.filter(
    move => move.game === 'four_in_row' && move.column !== 0
  );
  const move = vi.fn();
  render(
    <FourInRowBoard lng="fr" game={game} onMove={move} blocked={false} isCurrent={() => true} />
  );
  const columns = screen.getAllByRole('button');
  expect(columns[0]).toHaveAttribute('aria-disabled', 'true');
  fireEvent.click(columns[0]);
  expect(move).not.toHaveBeenCalled();
  fireEvent.keyDown(columns[0], { key: 'ArrowRight' });
  expect(columns[1]).toHaveFocus();
  fireEvent.click(columns[1]);
  expect(move).toHaveBeenCalledExactlyOnceWith({ game: 'four_in_row', column: 1 });
});

it('requires an explicit server-authorized Reversi pass and never passes automatically', () => {
  const game = arcadeFixture('reversi');
  game.position.board.fill(1);
  game.position.board[0] = game.position.board[63] = 0;
  game.position.board[1] = 2;
  game.position.turn = game.your_number = 2;
  game.legal_moves = [{ game: 'reversi', cell: null }];
  const move = vi.fn();
  render(
    <ReversiBoard lng="fr" game={game} onMove={move} blocked={false} isCurrent={() => true} />
  );
  expect(screen.getAllByRole('gridcell')).toHaveLength(64);
  expect(move).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'world.arcade.pass' }));
  expect(move).toHaveBeenCalledExactlyOnceWith({ game: 'reversi', cell: null });
});

it('keeps a focused pass readable while a suspended game refuses all activation', () => {
  const game = arcadeFixture('reversi');
  game.legal_moves = [{ game: 'reversi', cell: null }];
  const move = vi.fn();
  render(<ReversiBoard lng="fr" game={game} onMove={move} blocked isCurrent={() => true} />);
  const pass = screen.getByRole('button', { name: 'world.arcade.pass' });
  pass.focus();
  fireEvent.click(pass);
  expect(pass).toHaveFocus();
  expect(pass).toHaveAttribute('aria-disabled', 'true');
  expect(move).not.toHaveBeenCalled();
});

it('does not take focus from a cell already focused while the board mounts', () => {
  function FocusedBoard() {
    useLayoutEffect(() => {
      document.querySelector<HTMLButtonElement>('[data-world-game-cell="19"]')?.focus();
    }, []);
    return (
      <ReversiBoard
        lng="fr"
        game={arcadeFixture('reversi')}
        onMove={vi.fn()}
        blocked={false}
        isCurrent={() => true}
      />
    );
  }
  render(<FocusedBoard />);
  expect(screen.getAllByRole('gridcell')[19]).toHaveFocus();
});

it('rings where a piece would land in each column it may be dropped in, and nowhere else', () => {
  const game = arcadeFixture('four_in_row');
  game.position.board[35] = 1;
  game.position.board[28] = 2;
  for (let row = 0; row < 6; row++) game.position.board[row * 7 + 6] = row % 2 ? 2 : 1;
  game.legal_moves = game.legal_moves.filter(
    move => move.game === 'four_in_row' && move.column !== 6
  );
  const board = (blocked: boolean) => (
    <FourInRowBoard
      lng="fr"
      game={game}
      onMove={vi.fn()}
      blocked={blocked}
      isCurrent={() => true}
    />
  );
  const view = render(board(false));
  const landing = (column: number) =>
    document.querySelector(`[data-landing="${column}"]`)?.closest('td');
  // Column 1 already holds two pieces: the third lands on the fourth row from the top.
  expect(landing(0)).toHaveAttribute('aria-label', expect.stringContaining('"row":4,"column":1'));
  expect(landing(1)).toHaveAttribute('aria-label', expect.stringContaining('"row":6,"column":2'));
  expect(landing(6)).toBeUndefined();
  expect(document.querySelectorAll('[data-landing]')).toHaveLength(6);
  // The piece that waits over a column is a picture of the move, never a piece of the board.
  const columns = screen.getAllByRole('button');
  expect(columns).toHaveLength(7);
  for (const [index, column] of columns.entries()) {
    const ghost = column.querySelector('[data-world-ghost]');
    if (index === 6) expect(ghost).toBeNull();
    else {
      expect(ghost).toHaveAttribute('data-world-ghost', String(game.your_number));
      expect(ghost).toHaveAttribute('aria-hidden', 'true');
    }
  }
  expect(document.querySelectorAll('[data-world-piece]')).toHaveLength(8);
  // Out of turn or suspended, nothing is offered: no ring, no waiting piece.
  view.rerender(board(true));
  expect(document.querySelectorAll('[data-landing]')).toHaveLength(0);
  expect(document.querySelectorAll('[data-world-ghost]')).toHaveLength(0);
  for (const column of screen.getAllByRole('button'))
    expect(column).toHaveAttribute('aria-disabled', 'true');
});

it('previews a move on the cells it may be played on, and never as a piece of the board', () => {
  const game = arcadeFixture('reversi');
  const board = (blocked: boolean) => (
    <ReversiBoard lng="fr" game={game} onMove={vi.fn()} blocked={blocked} isCurrent={() => true} />
  );
  const view = render(board(false));
  const cells = screen.getAllByRole('gridcell');
  const previewed = cells.flatMap((cell, index) =>
    cell.querySelector('[data-world-ghost]') ? [index] : []
  );
  expect(previewed).toEqual([19, 26, 37, 44]);
  expect(cells[19].querySelector('[data-world-ghost]')).toHaveAttribute(
    'data-world-ghost',
    String(game.your_number)
  );
  expect(cells[19].querySelector('[data-world-piece]')).toBeNull();
  expect(screen.getByRole('grid').querySelectorAll('[data-world-piece]')).toHaveLength(4);
  view.rerender(board(true));
  expect(screen.getByRole('grid').querySelectorAll('[data-world-ghost]')).toHaveLength(0);
});

it('lights the line the server says won, and never one the board merely shows', () => {
  const game = arcadeFixture();
  game.position.board = [1, 1, 1, 2, 2, 0, 0, 0, 0];
  game.position.result = 'one';
  game.phase = 'finished';
  game.legal_moves = [];
  // A new object each time: the board reads what it is given, as the panel hands it.
  const board = () => (
    <TicTacToeBoard lng="fr" game={{ ...game }} onMove={vi.fn()} blocked isCurrent={() => true} />
  );
  const lit = () =>
    screen
      .getAllByRole('gridcell')
      .flatMap((cell, index) => (cell.hasAttribute('data-winning') ? [index] : []));
  // Ended without a winner: three aligned marks are only marks.
  game.reason = 'unavailable';
  game.winner = null;
  const view = render(board());
  expect(lit()).toEqual([]);
  expect(screen.getByRole('grid')).not.toHaveAttribute('data-won');
  // The server names the winner: its line is lit, on the cells and on their pieces.
  game.reason = 'win';
  game.winner = 1;
  view.rerender(board());
  expect(lit()).toEqual([0, 1, 2]);
  expect(screen.getByRole('grid')).toHaveAttribute('data-won', 'true');
  expect(
    screen.getByRole('grid').querySelectorAll('[data-world-piece][data-winning]')
  ).toHaveLength(3);
  // A winner by resignation owns no line: the other side's is not lit for it.
  game.reason = 'resigned';
  game.winner = 2;
  view.rerender(board());
  expect(lit()).toEqual([]);
  expect(screen.getByRole('grid')).not.toHaveAttribute('data-won');
});
