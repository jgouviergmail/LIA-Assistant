/**
 * The suite's present: every journey runs at ONE instant, never at the hour it is played.
 *
 * Journeys used to read the real clock, so each passed or failed by the hour CI reached it: the
 * inbox analysis dated a mail thirty minutes before `Date.now()` and lost its « today » when the
 * v7.0.0 run reached it at 00:01 Paris, and the companion dozes from 22:00 (2026-12-14). The
 * shared fixture now shifts every page's `Date` to E2E_NOW before the journey begins — a constant
 * offset on the real clock, so the date and the hour are E2E_NOW's while the clock still flows —
 * and a fixture is dated from that same instant:
 *
 * - a date a mock carries: `e2eIso(offsetMs)`, or `E2E_NOW` itself for arithmetic;
 * - a server's present when a request arrives (`server_now`, `server_time`): `suiteNow()` /
 *   `suiteIso()`, the very clock the page reads;
 * - an elapsed time the journey measures itself: `performance.now()`.
 *
 * Only `Date` moves: timers, `requestAnimationFrame` and `performance.now()` stay the browser's
 * own. Installing Playwright's clock on every page faked them too, and the chat's scroll logic
 * then paginated on its own (`chat-initial-scroll`, measured 2026-12-15). A journey that drives
 * time installs that clock itself, at `suiteNow()` or at an instant of its own (the last
 * installed wins); one that needs the real date says why (`test.use({ realClock: '<reason>' })`).
 * `src/__tests__/e2e-real-clock.guard.test.ts` refuses a wall-clock read in the suite's Node code
 * outside this module, an install that names no instant, and a page or a context left unshifted.
 *
 * E2E_NOW is a Wednesday at noon in Paris, the test account's zone, mid-month and far from a
 * change of clocks: a week either side stays in one month. Move it forward when the product's own
 * dated content (a release, an article) must lie in its past — never back to the real clock.
 */
/**
 * What the clock needs of a browser context; Playwright's `BrowserContext` has it. Named here,
 * never imported: unit tests share fixtures that import this module, so the production build
 * type-checks it, and that build installs the web package alone, never the e2e suite's
 * (`src/__tests__/production-typecheck-reach.guard.test.ts`, deploy of 2026-12-15).
 */
interface ClockContext {
  addInitScript(script: (shift: number) => void, arg: number): Promise<unknown>;
}

/** The instant every journey starts at, in milliseconds since the epoch. */
export const E2E_NOW = Date.parse('2026-12-16T11:00:00Z');

/**
 * The suite's present minus the machine's, fixed when a journey pins its clock; zero until then
 * and for a journey on the real date, so a unit test reusing a fixture (vitest never pins) reads
 * the machine's clock its page reads (`FocusWorkspace.application.test.tsx`, 2026-12-15). This
 * module is the ONE reader of the machine's clock in the suite: it maps that clock onto the
 * suite's present.
 */
let offset = 0;

/** The ISO instant `offsetMs` away from E2E_NOW: negative before it, positive after. */
export function e2eIso(offsetMs = 0): string {
  return new Date(E2E_NOW + offsetMs).toISOString();
}

/**
 * The page's present while the journey runs, in whole milliseconds: what `Date.now()` answers in
 * its page, so a mock answering with a server's present keeps the page's pace — E2E_NOW flowing
 * once the journey pinned its clock, the machine's otherwise. Called while the journey runs, never
 * at a module's import (the guard refuses it: nothing is pinned yet). A journey that installs
 * Playwright's clock and moves it (`pauseAt`, `runFor`, `setFixedTime`) reads the page's present
 * instead.
 */
export function suiteNow(): number {
  return Date.now() + offset;
}

/** `suiteNow()` as an ISO instant, `offsetMs` away from it. */
export function suiteIso(offsetMs = 0): string {
  return new Date(suiteNow() + offsetMs).toISOString();
}

/**
 * Runs in every document of a context: its `Date` reads the suite's present. A proxy, so
 * `instanceof Date`, `Date.parse`, `Date.UTC` and a subclass keep their native behaviour.
 *
 * Where a journey installs Playwright's clock (`__pwClock`), that clock is the page's time and the
 * shift steps aside: Playwright replays its clock on each new document from `Date.now()` minus its
 * server's own time, and a shifted `Date` made every replay jump by the offset (`mail-analysis`,
 * measured 2026-12-15).
 */
function shiftDate(shift: number): void {
  const NativeDate = Date;
  const present = (): number => NativeDate.now() + ('__pwClock' in globalThis ? 0 : shift);
  globalThis.Date = new Proxy(NativeDate, {
    construct(target, args, newTarget) {
      return Reflect.construct(target, args.length ? args : [present()], newTarget);
    },
    apply() {
      return new NativeDate(present()).toString();
    },
    get(target, key, receiver) {
      return key === 'now' ? present : Reflect.get(target, key, receiver);
    },
  });
}

/*
 * A WORKER keeps the machine's clock. No init script reaches one, and shifting it once Playwright
 * reports it races the dates it reads as it starts. The Word engine's document worker dates the
 * person's revisions and the page compares them with its own clock: under the page's shift alone a
 * proposal never recognised the person's revision (`writing-proposal`, every run; on the real
 * date, every run passed — measured 2026-12-15). A journey whose page compares a worker's dates
 * with its own runs on the real date and says why (`realClock`): a deterministic exception, never
 * a race.
 */

/** Start the journey's present: the context's pages read E2E_NOW, flowing from now on. */
export async function pinSuiteClock(context: ClockContext): Promise<void> {
  offset = E2E_NOW - Date.now();
  await context.addInitScript(shiftDate, offset);
}

/** Another context of the same journey (a second person, a second device) joins its present. */
export async function joinSuiteClock(context: ClockContext): Promise<void> {
  await context.addInitScript(shiftDate, offset);
}

/**
 * A journey on the real date (`realClock`): `suiteNow()` reads the machine's clock again, never
 * the offset a previous journey of this worker pinned.
 */
export function releaseSuiteClock(): void {
  offset = 0;
}
