# ADR-352: Position before places in every display mode

**Status:** Accepted

**Date:** 2026-10-19

## Context

A list of Google Places is easier to compare geographically on one map.
Requiring a particular response format hides that context from people who
prefer HTML or Markdown. Loading an interactive map automatically would spend
and contact Google before the person chose to activate it.

## Decision

For a new answer containing selected native Google Places, project one bounded
Position card before the individual place cards in every display mode. Keep
the native places and coordinates as the source of truth; do not geocode names
again or infer places from generated prose. Include a usable source list when
coordinates or interactive configuration are missing.

The card appears automatically. Its click discloses the current cost and obtains
the existing server-side Maps admission before loading the shared Google Maps
SDK. Reuse the routes map loader, account ownership fencing and payment ledger.
One map activation owns one admission; remounts, concurrent loaders and late
callbacks cannot bill or publish into another account. Markers, overlapping
locations and viewport fitting use the selected coordinates. Bounded fallback
content covers missing coordinates or display limits.

The operator explicitly provides a browser key and Cloud map ID. Browser
credentials need provider restrictions; they are visible by design. A DEV
demonstration map ID is never accepted as production configuration. An unavailable
configuration renders a compact, informative state rather than a blank stage.

## Consequences and verification

This changes the layout of newly generated answers; it does not rewrite
historical answers. There is no new model call, search, memory or LangGraph key.
Native API/ledger tests and browser journeys cover owner changes, cost refusal,
network failure, keyboard activation, narrow screens and reduced motion.
Browser tests control SDK and API responses; they do not prove Google's actual
tile delivery or charge on a real browser key.

See [HTML cards and map configuration](../technical/HTML_CARDS.md).

## Amendment 2026-11-23: the map comes by itself once its card is looked at (owner)

The click was a step nobody needed: the owner asked for the interactive map
directly, knowing that a map is billed where it is built and that Google is then
contacted without a click. The decision above is reversed on that point alone,
for the three paid maps (Position, the address of a LOCATION card, routes), new
answers and history alike.

1. **Looked at, not mounted.** An offered map (configured, priced, a signed-in
   owner, something to show) asks for its admission once its card has STAYED on
   screen: a quarter of it, for 300 ms (`PAID_MAP_VISIBLE_SHARE`,
   `PAID_MAP_DWELL_MS`, [usePaidMap.ts](../../apps/web/src/hooks/usePaidMap.ts)).
   A card under a fold nobody opened is not mounted; a card nobody scrolled to
   is never asked for. The wait is what keeps a thread flung through, or one
   that opens at its top before it jumps to its end, from spending a bill and
   one of the minute's few admissions on a map nobody looked at.
2. **The admission is unchanged.** The account's and the instance's ceilings,
   the per-user rate limit, the signed grant, the report at construction and
   the owner fencing are the ones described above; the cost stays written
   beside the map. One mounted card attempts ONE admission by itself.
3. **A refusal nobody asked for says nothing.** The card returns to the form it
   had before (preview or source list) and ASKS: the explicit control comes
   back, and stays once shown, busy or done, so the focus of whoever presses it
   is kept. A load the person asked for tells its failure. A map that fails
   after it was built asks the person; nothing reloads by itself.
4. **The place is kept.** The Position card holds its stage while its map is
   coming, so the card does not grow under the reader, and retracts to its
   compact form where its own load was refused. This narrows
   [ADR-356](ADR-356-Responsive-Position-Details-And-Shared-Place-Numbers.md)'s
   « no canvas before activation » to the card that is asked for.

Consequences: every card looked at afresh builds a map, so a discussion reopened
on an answer that ends with a map is one construction each time, bounded by the
rate limit and the ceilings and counted like any other. An engine that cannot
watch the screen keeps the explicit control. Verification: the hook's own tests
on an owned clock (left before the wait ended, refused, unwatchable, failed
afterwards; nine mutants each turn one red), the three card suites, and the
browser journeys of the three cards, including a card above the screen that is
never asked for until scrolled to and a fold that asks for nothing while closed.
They control the SDK and the API: they do not qualify Google's charge.
