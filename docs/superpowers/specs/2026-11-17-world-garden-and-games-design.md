# LIA World: a garden of small discoveries

Status: approved by the owner on 2026-11-17; implementation authorized. No product
implementation is claimed by this document. The owner requested richer and more varied trees,
natural density and placement, detailed environmental animation, finer materials
and lighting placement, and smoother, more attractive game interfaces with a
little humour.

## Intent and visual direction

Make the existing inhabited isometric campus feel cultivated, alive and worth
looking around. A person should recognise places by their planting and light,
notice small believable events while lingering, and enjoy playing with objects
that look carefully made. Keep the current colourful LIA identity and the native
application typography. The earlier request for richer colours remains relevant;
the [previous visual refinement](../plans/2026-10-28-world-visual-refinement.md)
records it. Tilt-shift remains outside this design.

The design recommendation is **a garden of small discoveries**: open lawns and
clear paths between irregular groves, distinctive trees, warm lanterns and quiet
animal behaviour. The arcade becomes a small salon of crafted board games.
Humour is a detail one notices, with long quiet intervals between appearances.

## Approaches considered

| Approach | Benefit | Trade-off | Decision |
| --- | --- | --- | --- |
| Material and colour retouch only | Small implementation surface | Repeated tree silhouettes, regular spacing and generic game layouts remain | Insufficient for the request |
| Composed garden and crafted games, within the existing renderer | Improves composition, objects and interactions together while retaining World identity | Requires coordinated geometry, rendering and interface qualification | Approved by the owner on 2026-11-17 |
| New visual style and rendering engine | Broad freedom over lighting and geometry | Reopens the established art direction, assets and device support | Outside this request |

## Evidence and scope

The current development preview was inspected at
`https://localhost:3000/fr/world-preview`, including the garden at normal zoom.
It shows wide tiled lawns, similarly sized isolated trees and lanterns with weak
spatial grouping. This account-free preview establishes the scene's appearance,
not shared-game behaviour. The game assessment is based on source inspection.

The implementation authorities are:

- [Garden placement](../../../apps/web/src/features/world/house-garden.ts),
  [scene composition](../../../apps/web/src/features/world/definition.ts) and
  [theatre geometry](../../../apps/web/src/features/world/theatre-pavilion.ts).
- [Tree painting](../../../apps/web/src/features/world/art/trees.ts),
  [texture identities](../../../apps/web/src/features/world/art/prop-style.ts),
  [ambient positions](../../../apps/web/src/features/world/world-life.ts) and
  [renderer](../../../apps/web/src/features/world/renderer.ts).
- [Arcade panel](../../../apps/web/src/features/world/WorldArcadePanel.tsx),
  [arcade content](../../../apps/web/src/features/world/WorldArcadeContent.tsx),
  [boards](../../../apps/web/src/features/world/games/GameBoard.tsx) and
  [game client](../../../apps/web/src/features/world/game-client.ts).

This work covers the existing garden, perimeter planting, terrace transitions,
lanterns, ambient life and the three existing games: Tic-tac-toe, Four in a row
and Reversi. Preserve the house's room identities, Focus and Theatre experiences,
social interactions and existing game rules. No new game, progression system,
provider call, dependency or account preference is proposed.

## Landscape composition

### Planting and silhouettes

Replace repeated perimeter rows with authored asymmetric groups, varied gaps and
occasional isolated specimens. Positions are deterministic and shared; they do
not reroll at page load. Start the composition with roughly half as many trees
again as the current scene, then tune the exact authored count against the views,
walkable routes and measured rendering budget. This is a design target, not a
published runtime count or a condition to fill every available space.

Give trees six visibly different silhouettes:

| Tree family | Form and detail | Intended location |
| --- | --- | --- |
| Broad deciduous tree | Low branching fork, wide asymmetric crown, layered shade | Rear groves and one generous focal specimen |
| Birch | Slender pale trunk, darker bark marks, airy foliage | Small loose groups along lighter edges |
| Conifer | Uneven tier lengths and a readable tapered silhouette | A few deeper green perimeter accents |
| Flowering tree | Lower spreading crown, flowers concentrated on branches | Terrace transition and selected garden views |
| Willow | Arched branches and hanging foliage clear of the water access | Pond edge, away from the fishing approach |
| Maple | Open branching, distinctive crown, strong autumn colour | Path bends and smaller garden groups |

Use a finite, authored set of sizes and crown variants. Species and maturity are
explicit tree presentation data, not inferred from a generic colour token or a
coordinate hash. Reuse each combination across the scene. Spring blossoms belong
to flowering trees; autumn variation follows species; winter deciduous crowns
become visibly sparse while conifers retain their structure. Neutral preview
mode keeps a deliberate representative palette.

Arrange the garden as connected places:

- A terrace edge with low planting and a few flowering crowns framing the view.
- An open central promenade with readable branching routes and unobstructed seats.
- A pond pocket with the willow, reeds, stone and a calm view of the water.
- Denser rear and side groves with smaller trees at their edges and uneven gaps.
- An eastern transition preserving the Theatre entrance and its entire corridor.

Tree trunks, lantern bases and rocks remain real obstacles. Preserve all doors,
arrival points, seat approaches, garden activities and the private-home entrance.
Canopies may overlap visually where depth ordering is correct; they must not
hide a target without the established occlusion and picking behaviour.

### Ground, materials and light

Reduce the visual lawn grid and repeated tile seams while retaining readable
path edges. Concentrate detail where it has a physical reason: soil around roots,
leaf litter below deciduous trees, grass tufts on grove edges, sparse moss on
shaded stones, timber grain along boards, and slight wear at path transitions.
Do not distribute the same decoration beside every tree.

Retain the established glazed teal, oak, limestone and copper material language;
use richer green families and distinct seasonal accents. For scene art, the
existing approved palette is the reference: teal `#249b93`, foliage `#4b925d`,
limestone `#f1e8d3`, oak `#bb8a52`, copper `#d87753`, violet `#8665b5`.
Application chrome continues to use the person's theme tokens.

Recompose the lanterns by purpose: terrace threshold, path junction, seating
pocket and destination entrance. Set them just outside walking space, clear of
seats and tree trunks. Refine the grounded base, metal joints, glass depth and
cap. Warm pools of light should clarify the route at dusk and night without
covering the garden with overlapping bright discs. Keep the existing shared
halo technique and baked contact detail rather than adding real-time shadows.

## Environmental motion and humour

Motion uses the existing runtime clock, visibility culling and quality settings.
Give each vignette a beginning, a short action and a longer rest. Avoid identical
phases across adjacent objects. A quiet decorative breeze may be shared by
reed tips and a few leaves; the current weather payload does not provide wind
speed, so this must not be presented as measured local wind.

The proposed finished set is deliberately small:

| Micro-scene | Behaviour | Character |
| --- | --- | --- |
| Garden bird | Glide, land on an authored safe perch, glance twice, rest, leave | Briefly inspects the seat as if checking a reservation |
| Butterfly | Travel between flower patches, settle with folded wings, depart | Occasionally inspects a lantern, then chooses the flowers |
| Pond | Fish pause below a lily, change direction smoothly; occasional surface ring | Quiet rather than continuously busy |
| Plant life | Rooted reeds flex; an occasional seasonal leaf or petal settles | Different phases and long still periods |
| Existing indoor cat | Walk a short route, stop, stretch, settle down | An unhurried decision to do absolutely nothing |

Use authored landing positions outside avatar routes. Existing interactive animals
retain one shared position function for drawing and picking. Animals do not chase
people or create new gameplay state. No autonomous text bubble or sound is added.
Any witty interface line belongs in the normal translated DOM, not in textures.

Tree trunks and their contact shadows stay anchored. The first implementation
uses static detailed crowns plus bounded leaf accents; it does not require a
new separate canopy simulation. Reduced motion and photo mode show a composed
resting scene, with no decorative movement or animation-dependent information.

## Game interface design

### Shared composition

Keep the native modal, account ownership and focus-return mechanism. Give the
arcade a content-sensitive presentation without changing other activity panels.
On desktop, use the available panel width for the board and a compact player
strip. On mobile, reserve almost all horizontal space for play and allow vertical
scroll for rules and secondary actions. Avoid multiple nested scrolling regions.

The stable order is:

1. Game name and restrained exit control.
2. Two player positions, each with its mark and name; a clear active-turn cue.
3. Status and a quiet server-based clock in stable space.
4. The board, the main visual object.
5. Result or invitation when relevant, followed by the appropriate action.
6. Collapsible rules and keyboard guidance.

Use the application's existing typeface, clear weight hierarchy and tabular clock
digits. Keep player names legible, allow wrapping and never let them push the
board outside the panel. Distinguish players by shape as well as colour.

The lobby contains a decorative preview of the selected board, its one-line
objective, and clear choices to play with the computer or wait for someone.
The preview is labelled as decorative and cannot be mistaken for a live result.
Waiting, full-table, invitation and resume states keep the same visual structure.

### Individual boards

| Game | Visual object | Confirmed-action feedback |
| --- | --- | --- |
| Tic-tac-toe | A lightly textured ivory tablet, engraved divisions, solid cross and ring in teal and copper | Short weighted placement, with no font-dependent game glyph |
| Four in a row | A recognisable upright frame with circular recesses and distinct solid/ringed counters | Column focus/hover guide and a brief fall of newly confirmed counters |
| Reversi | Deep green playing surface, narrow oak rim, ivory and charcoal discs with restrained thickness | Short flips of discs whose confirmed values changed |

Reversi may show the exact current disc counts computed from the received board;
the server's result remains the sole victory verdict. Highlight the latest
confirmed changed cells subtly. Do not add a browser winner detector or imply
chronological order when the server delivered several changes together.

Use brief movement, approximately 120–240 ms as an initial design range, with
immediate final state under reduced motion. Animation never delays the next
allowed action. Initial opening, reconnect, generation change and a new round
render the final board immediately. Subsequent continuous revisions may animate
only actual board differences; a mere invitation/status update moves no pieces.

At the end, keep the board visible and show a compact result and rematch action.
An example optional French line is « La revanche est un projet parfaitement
raisonnable. » It accompanies the actual result; it never substitutes for status,
mocks a loss, or appears during network uncertainty. Translate any retained line
into all supported locales. Do not add confetti, new sound or ranking claims.

### Interaction contract

Retain authoritative legal moves, command ownership, revision fencing,
invitation consent, explicit Reversi pass and rematch agreement. A pressed button
may respond immediately; a piece appears only after server confirmation. An
invitation must continue to explain that accepting starts a fresh board.
Uncertain commands retain a readable resynchronization path without replay.

Keep native DOM grids, translated accessible names and the current arrow,
Home/End and Enter/Space behaviour. Preserve focus while a command is pending.
Primary controls aim for the existing 44-pixel target. Reversi's eight columns
cannot all be 44 pixels wide on a 320-pixel screen: retain at least the existing
32-pixel cell affordance, recover width from panel padding and explicitly verify
local board overflow if needed. The page and close control must remain reachable.
No rule or input behaviour depends on hover or on an animation finishing.

## Technical integration and boundaries

- Stay with the original Canvas renderer and React interfaces. Reuse the shared
  time, atmosphere, quality and reduced-motion mechanisms.
- Introduce tree-specific finite presentation identities. Do not expand the
  generic variant modulo used by unrelated props. The visual identity must be
  included consistently in colour/mask texture keys and seasonal invalidation.
- A broad crown requires correct sprite bounds, culling, depth ordering, picking
  and occlusion together. Ground collision represents the authored trunk/root
  footprint, not an unnecessarily impassable square covering the whole crown.
  Audit the current bounds contract before implementing that distinction.
- Positions and collision are shared geometry. Update the scene version and
  regenerate the existing server catalogue with
  [world-catalogue.cjs](../../../scripts/world-catalogue.cjs); wire any new authored
  module into its explicit dependency set. Do not hand-edit generated geometry.
- Measure finite texture combinations and actual retained bytes. Add no
  per-tree/per-frame texture identity and no independent animation timer.
- Keep ambient movement local to visible objects and quality budgets. No new
  persistent simulation, websocket message or backend actor is required.
- Preserve concurrent Focus/Theatre work. Re-read shared hosts and geometry
  immediately before editing; keep changes cohesive and local to this request.
- Do not operate Git, deploy, restart shared services or alter real account data.
  Shared-world qualification uses owned disposable services and fictional users.

## Acceptance and verification

Capture the baseline before implementation, then matching garden, pond,
terrace and Theatre approach views at normal, near and far zoom. Compare day,
dusk and night, representative seasons, weather, reduced motion and the photo
render. Inspect ground contact, crown clipping, canopy overlap, lamp placement
and reachable entrances. Review a short motion capture, because screenshots
cannot show resting intervals or credible transitions.

For each game, capture lobby, active play, invitation, pending/uncertain command,
result and rematch. Exercise keyboard and touch layouts, long player names,
light/dark themes, reduced motion, narrow portrait and landscape, and reflow.
Extend the hermetic browser scenarios to all three games. Prove that refusal
adds no piece, reconnection replays no animation and confirmed changes preserve
focus and legal input. Keep the native multiplayer tests as a distinct proof.

Run the existing geometry, circulation, pose, seasonal-art, culling, texture,
lighting, ambient-life, board, client, clock and localization suites. Add
behavioural proofs where the new composition or motion introduces a new risk.
Run the relevant fresh frontend/static/i18n/coverage gates, catalogue freshness
and backend World geometry tests. Catalogue changes require a disposable native
shared-world proof; a pure visual preview cannot establish server agreement.

Repository-wide gates that invoke Git need reconciliation with the owner's
no-Git instruction: use their filesystem equivalents where available, and report
the exact missing index-based gate without claiming it passed. No threshold,
baseline, timeout or oracle is weakened to absorb a regression.

Compare cold/warm frame timing and texture memory on the same scene, viewport,
quality and build mode. Existing performance budgets remain the ceiling. If the
proposed planting exceeds them, reduce texture combinations and decorative
density before increasing resource use. Capture desktop and low-quality mobile
evidence separately; desktop browser emulation does not establish physical-phone
performance or assistive-technology acceptance.

Success means visibly distinct tree families, composed density, purposeful light,
quiet believable motion and game interfaces that feel like finished objects.
Report exact commands, results, warnings and limits. Owner visual acceptance is
a separate conclusion from automated checks.

## Handoff

After owner approval, write the implementation plan and deliver cohesive slices:
landscape and tree geometry; materials and lanterns; environmental vignettes;
shared game presentation and individual boards; integrated visual and behavioural
qualification. This is sequencing guidance, not a completed implementation plan.
The builder chooses exact coordinates, small drawing primitives and module
boundaries within the constraints above; changing game rules or redesigning
another World experience requires a separate decision.
