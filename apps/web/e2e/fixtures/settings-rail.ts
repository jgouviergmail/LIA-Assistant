import { expect, type Locator } from '@playwright/test';

/**
 * The settings rail folds its groups, and folds them closed (owner request
 * 2026-12-23): on arrival it shows its bands and no row, but the group of the
 * section shown in the pane. A journey reaches a row the way a reader does —
 * by the band above it.
 */

/**
 * The band of one group of the settings rail: the `<summary>` its label stands in.
 *
 * @param nav - The settings rail (`settings.shell.nav_label`).
 * @param group - The band's label in the journey's language (`settings.groups.*`).
 * @returns The band, whether its group is folded or not.
 */
export function settingsGroupBand(nav: Locator, group: string): Locator {
  return nav.locator('summary').filter({ has: nav.page().getByText(group, { exact: true }) });
}

/**
 * Unfold one group of the settings rail by its band.
 *
 * A group already open is left open (a second press would fold it): the group
 * of the section a journey arrived on unfolds by itself.
 *
 * @param nav - The settings rail (`settings.shell.nav_label`).
 * @param group - The band's label in the journey's language (`settings.groups.*`).
 * @returns The band, a `<summary>`.
 */
export async function openSettingsGroup(nav: Locator, group: string): Promise<Locator> {
  const band = settingsGroupBand(nav, group);
  await expect(band).toHaveCount(1);
  const fold = band.locator('xpath=..');
  if ((await fold.getAttribute('open')) === null) await band.click();
  await expect(fold).toHaveAttribute('open');
  return band;
}

/**
 * Unfold every group of the settings rail.
 *
 * For a journey whose subject is what the rail LISTS (a section withdrawn, a
 * section offered) or how tall the page is: folded, the rail shows no row at
 * all, so « this row is absent » would hold for every row and prove nothing.
 *
 * @param nav - The settings rail, once drawn.
 */
export async function unfoldSettingsRail(nav: Locator): Promise<void> {
  const folded = nav.locator('details:not([open]) > summary');
  await expect(nav.locator('summary').first()).toBeVisible();
  // One press opens one group: the first folded band is a new one each time.
  for (let left = await folded.count(); left > 0; left -= 1) {
    await folded.first().click();
    await expect(folded).toHaveCount(left - 1);
  }
}
