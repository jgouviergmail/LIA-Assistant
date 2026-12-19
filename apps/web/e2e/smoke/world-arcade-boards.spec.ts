/** Hermetic snapshots exercise the other two crafted boards across viewports. */
import { test, expect } from '../fixtures';
import { installInertWorldAdmission, type WorldCommandAuthority } from '../fixtures/world-session';
import { appConfig } from '../fixtures/dashboard-shell';
import { enterWorld } from '../fixtures/world-admission';
import { clickWorldProp } from '../fixtures/world-scene-navigation';
import { WORLD } from '../../src/features/world/definition';
import { compileGameCabinets, type GameKind } from '../../src/features/world/game-catalogue';
import { arcadeFixture } from '../../src/features/world/__tests__/fixtures/arcade';
import en from '../../locales/en/translation.json';
import { suiteNow } from '../fixtures/clock';

for (const kind of ['four_in_row', 'reversi'] as const satisfies readonly GameKind[]) {
  for (const [device, viewport] of [
    ['narrow', { width: 320, height: 740 }],
    ['desktop', { width: 1280, height: 900 }],
    ['landscape-dark', { width: 740, height: 320 }],
  ] as const) {
    test(`${kind} keeps focus and draws confirmed moves on ${device} with reduced motion`, async ({
      page,
      authenticate,
      mockApi,
    }, info) => {
      await page.setViewportSize(
        device === 'landscape-dark' ? { width: 1280, height: 900 } : viewport
      );
      await page.emulateMedia({ reducedMotion: 'reduce' });
      const user = await authenticate();
      const game = arcadeFixture(kind);
      game.players[0].id = user.id;
      game.turn_until = suiteNow() / 1000 + 60;
      game.expires_at = suiteNow() / 1000 + 900;
      const cabinet = compileGameCabinets(WORLD).find(item => item.id === game.cabinet);
      const prop = WORLD.props.find(item => item.id === cabinet?.prop);
      if (!cabinet || !prop) throw new Error('Missing arcade geometry');
      let release: (() => void) | undefined;
      const gate = new Promise<void>(resolve => {
        release = resolve;
      });
      const actions: string[] = [];
      const authority: WorldCommandAuthority = {
        initial: {
          game,
          cabinets: [{ cabinet: game.cabinet, availability: 'full', round_id: null, revision: 0 }],
        },
        async answer({ type, seq, frame }) {
          if (
            type !== 'game' ||
            seq === null ||
            frame.action !== 'move' ||
            typeof frame.action_id !== 'string'
          )
            return undefined;
          actions.push('move');
          await gate;
          const board = [...game.position.board];
          if (kind === 'four_in_row') board[35] = 1;
          else {
            board[19] = 1;
            board[27] = 1;
          }
          const next = { ...game, revision: 1, position: { ...game.position, board } };
          return {
            game: next,
            receipt: {
              seq,
              kind: 'game',
              outcome: {
                action_id: frame.action_id,
                result: 'accepted',
                round_id: game.round_id,
                revision: 1,
              },
            },
          };
        },
      };
      await installInertWorldAdmission(page, user.id, {
        spawn: cabinet.approach,
        commands: authority,
      });
      await mockApi([
        {
          url: '**/api/v1/config',
          json: {
            ...appConfig,
            features: { ...appConfig.features, world_enabled: true, world_arcade_enabled: true },
          },
        },
      ]);
      await page.goto('/en/dashboard/world');
      if (device === 'landscape-dark') {
        await page
          .getByRole('button', { name: 'Switch to dark mode', exact: true })
          .first()
          .click();
        await expect(page.locator('html')).toHaveClass(/dark/);
      }
      await enterWorld(page);
      await clickWorldProp(page, prop, id => en.world.zones[id as keyof typeof en.world.zones]);
      const dialog = page.getByRole('dialog', {
        name: en.world.arcade.games[kind].title,
        exact: true,
      });
      await expect(dialog).toBeVisible({ timeout: 30_000 });
      if (device === 'landscape-dark') await page.setViewportSize(viewport);
      if (device === 'desktop') {
        const bounds = await dialog.boundingBox();
        expect(bounds?.height).toBeLessThan(800);
      }
      const control =
        kind === 'four_in_row'
          ? dialog.locator('[data-world-game-column="0"]')
          : dialog.locator('[data-world-game-cell="19"]');
      await expect(control).not.toHaveAttribute('aria-disabled', 'true');
      await control.focus();
      await page.keyboard.press('Enter');
      await expect.poll(() => actions.length).toBe(1);
      await expect(control).toBeFocused();
      const piece =
        kind === 'four_in_row' ? dialog.locator('tbody tr').nth(5).locator('td').first() : control;
      await expect(piece.locator('[data-world-piece]')).toHaveCount(0);
      release?.();
      await expect(piece.locator('[data-world-piece="1"]')).toBeVisible();
      await expect(control).toBeFocused();
      await expect(piece.locator('[data-world-piece]')).toHaveCSS('animation-name', 'none');
      if (device === 'landscape-dark') {
        const rules = dialog.locator('summary');
        await rules.scrollIntoViewIfNeeded();
        await rules.click();
        await expect(dialog.getByText(en.world.arcade.games[kind].rules)).toBeVisible();
        const leave = dialog.getByRole('button', { name: en.world.arcade.leave, exact: true });
        await leave.scrollIntoViewIfNeeded();
        await expect(leave).toBeVisible();
      }
      await page.screenshot({ path: info.outputPath(`${kind}-${device}.png`) });
    });
  }
}
