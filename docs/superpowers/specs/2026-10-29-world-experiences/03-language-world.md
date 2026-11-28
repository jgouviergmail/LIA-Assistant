# Language immersion quarter — World implantation

**19 November 2026 · Proposed authored scene.** [Workspace and journeys](03-language-design.md) ·
[Source and contracts](03-language-contracts.md) · [Spatial evidence](03-language-qualification.md#ux-and-spatial-acceptance).

## What is on the campus today

Read from the Git index and checked against working paths for this surface. The [campus
definition](../../../../apps/web/src/features/world/definition.ts) is `lia-campus` v22 with
a 98 × 84 floor at the inspected snapshot. The house, furniture and garden use a house
authoring offset. The [Theatre pavilion](../../../../apps/web/src/features/world/theatre-pavilion.ts)
uses global coordinates and occupies x=78, y=35, w=16, h=14. Its south door leads to
arrival (85.5, 47.5). Terrace paths x=66–77 at y=50–52 feed the forecourt
x=76–95 at y=49–54. The home (x=52–67, y=62–74) and the garden zone
(x=11–72, y=55–81) occupy the south. The authored garden planting extends farther east
than the garden zone, with trees, flowers and rocks east and southeast of the pavilion.
[Focus's lounge sofa](../../../../apps/web/src/features/world/house-furniture.ts) is
in the house's authored furniture and launches a workspace activity.

The [generated floor](../../../../apps/api/src/domains/world/assets/campus-v1.json)
contains the authored geometry, blocking bitmap and interaction poses. A static
comparison found equivalent working and indexed catalogue bytes after newline
normalization. The World authoring paths had no staged/working delta at the initial
inspection. The stated coordinates are observed facts, and the proposed extension
is subject to a re-read of this surface before implementation.

## Placement and approach

| Site | Benefit | Material cost |
|---|---|---|
| South-east within the existing campus | Short transition from the forecourt and current map dimensions. | The outer garden is planted even beyond its labelled zone. The compact candidate crosses tall tree crowns/trunks and a rock bordering the walk. Carving a square could remove recent garden work or obscure doors. |
| North-east between house and old outer margin | Can stay within current bounds and offer green edges. | Longer, less legible approach behind the Theatre and its poplar screen. Existing trees and props require a weaving route or relocation. |
| **Recommended · short extension east from the forecourt** | A separate, clearly signed paved street and pocket square along the current terrace axis, preserving the house, pavilion, garden and authored positions. | Extend the floor, map framing and compiled collision catalogue together. The seam and raster cost require explicit proof. |

Proposed global extent `118 × 84`, same origin, keeping all current positions, IDs,
poses, house offset and spawn points. The new zone `language-quarter` is x=100, y=47,
w=15, h=14 (half-open footprint), outdoors. New tiles are a small extension of the
campus, with grass and a low planting margin on the east edge. A three-cell path from
the eastern forecourt follows y=51–53, x=96–99. The route enters at (100.5, 52.5),
continues along a clear aisle at y=52–54, and ends at a turning square around
(112.5, 54.5). The current bitmap is open in all cells x=92–97, y=51–53.
That static observation provides a candidate join. Reachability and sightlines
after adding new props still require testing with real actor clearance.

### Annotated proposed plan

~~~mermaid
flowchart LR
    terrace["Terrace walk / house"] <-->|"existing path y 50–52"| court["Theatre forecourt<br/>x 76–95, y 49–54"]
    court <-->|"extend at x 96–99 / y 51–53"| gate["Quarter sign and arrival<br/>(100.5, 52.5)"]
    gate <-->|"open stone aisle y 52–54"| square["Turning square<br/>(112.5, 54.5)"]
    square <-->|"walk up to (104.5, 51.5)"| station["Station counter x 101–106<br/>Change a ticket"]
    square <-->|"walk up to (111.5, 51.5)"| cafe["Café counter x 108–114<br/>Order and confirm"]
    station -. "explicit local action" .-> panel["Private practice workspace"]
    cafe -. "explicit local action" .-> panel
~~~

The station branch can be taken directly from the aisle as soon as the counter is
visible. The double-headed path shows the return to the campus. The interaction is
offered at the approach point and in the accessible catalogue. Movement alone starts
no exercise or microphone. [Scene approaches](../../../../apps/web/src/features/world/scene-interactions.ts)
already distinguish prediction, approach and arrival, including movement that depends
on authoritative acknowledgement. The default entrance faces the two counters. A small
directional sign on the far side of the existing path near (94.5, 51) is a candidate
only if the complete collision and picking proof confirms it leaves the current
pavilion action/aisle clear. Otherwise the path's pavement change and quarter marker
carry the wayfinding. Both signs show localized public words, with a DOM name/action.

| Element | Planned volume and materials | Readable action |
|---|---|---|
| Junction and entrance | Existing path continues to pale pavers with a darker low curb, a timber post with an ivory board and a speech-bubble emblem on the far side. Low plants and a small wall lamp frame without crossing the walk. | « Quartier des langues ». The map and the Places entry advertise it as a destination. |
| Station | x=101–106, y=47–50. Low cream masonry booth, muted blue enamel canopy/backboard on the far side, a clock, rail pictogram and a timber counter with a ticket holder. Candidate counter height about 1.0 tile, far detail up to 2.4. The near side is open. | « Guichet de la gare » · « Changer un billet ». Fictitious departure cards cue time and price. |
| Café | x=108–114, y=47–50. Warm terracotta counter with a sage fabric awning held at the rear, two cups, a pictogram and one low round table outside the clear walkway. Door-facing edge is open. | « Café » · « Commander et vérifier ». A public fictional menu card cues order and substitution. |
| Square/return | Shared warm stone, one low directional board, seat outside the turning path and warm static pools of light using existing night fixtures. Near-side edging at or below about 0.6 tile. | Clear reverse route to « Théâtre / Maison ». Nothing has to be unlocked to leave. |

Two open stalls facing the same street give landmarks without building a third room or
duplicating the map for each language. Angular silhouettes, icons and material fallbacks
must survive day/night, low raster quality and small viewing axes. UI-localized venue
names are mirrored in the search/DOM. The selected target and level appear in the
private preparation and pinned objective, never on signs, avatars or open captions.
Foliage stays behind or to the side of the walking sightline. Props sit on visible
ground/supports, with heights, render bounds and pick surfaces declared in the art
module. The Theatre's [baked art](../../../../apps/web/src/features/world/art/theatre.ts)
and [garden art tests](../../../../apps/web/src/features/world/__tests__/garden-art-bounds.test.ts)
are references for body volumes and bounds. Keep static art cached and avoid a new
ambient sound loop, moving crowd or per-frame text/model call.

## From source to playable space

| Existing index anchor | Transfer to Language | Future verification |
|---|---|---|
| [Theatre authoring](../../../../apps/web/src/features/world/theatre-pavilion.ts), [house test](../../../../apps/web/src/features/world/__tests__/theatre-house.test.ts), [pavilion test](../../../../apps/web/src/features/world/__tests__/theatre-pavilion.test.ts) | Visible far volumes and low near edges, continuous walkway, reachable activity points and out-and-back travel. | Assert counter shapes and mask bounds on the intended sightlines, near edges below the proposed envelope and every approach clear despite decorations/turning. Check bidirectional walking with collision radius and previous campus arrivals. Inspect rendered silhouettes at normal camera. |
| [Navigation](../../../../apps/web/src/features/world/navigation.ts), [approaches](../../../../apps/web/src/features/world/scene-interactions.ts), [server collision](../../../../apps/api/src/domains/world/collision.py), [command authority](../../../../apps/api/src/domains/world/authority.py) | Same authored cells, shoulder clearance, client prediction and final server authority. Zone and props describe public affordances. Training commands authorize themselves. | Compare compiled bitmap with the new TypeScript definition and exercise actual move/route/arrive from the house and back, blocked diagonal, return from both counters, resize/reconnect and old client/new scene mismatch. Near a prop, click or native interaction opens once; abort/remote arrival opens nothing. |
| [Activity catalogue](../../../../apps/web/src/features/world/activity-catalogue.ts), [entry](../../../../apps/web/src/features/world/activity-entry.ts), [controls](../../../../apps/web/src/features/world/WorldFunctionControls.tsx), [workspace panel](../../../../apps/web/src/features/world/WorldWorkspacePanel.tsx) and [account guard](../../../../apps/web/src/features/world/WorldAccountGuard.tsx) | Typed public place-to-venue seed. Same private host for both activities. | Choose either place from a touch or keyboard-accessible Places/Functions list and via navigation. Verify native dashboard parity, enabled/records-only states, one panel open, and correct focus return. Neither public authoring nor the event stream carries an attempt or settings ID. |
| [Catalogue generator](../../../../scripts/world-catalogue.cjs), [floor](../../../../apps/api/src/domains/world/assets/campus-v1.json) and [World architecture](../../../architecture/ADR-365-Private-Native-LIA-In-An-Authoritative-Isometric-World.md) | Add the authored district dependency and version the scene through the existing generator. The API consumes the same built world/pose catalogue at startup. | After authorization, compare current scene version, reconnect and saved route/presence behavior across process/client refresh. Old physical points remain walkable. Verify authored/server parity, pose and game inventories, generation check and rollback/mixed-version refusal. |
| [Minimap](../../../../apps/web/src/features/world/WorldMinimap.tsx), [projection and zoom](../../../../apps/web/src/features/world/geometry.ts), [renderer](../../../../apps/web/src/features/world/renderer.ts), [occlusion](../../../../apps/web/src/features/world/occlusion.ts) and [World reference](../../../technical/WORLD_PROTOTYPE.md) | Extend map scales and reprojection with bounds. Preserve follow, anchored pinch/wheel, keyboard pan/return, layer order, culling, sprite caching and quality tiers. | At spawn, terrace and least/normal/max zoom, trace the route in both directions. Rehearse low/balanced/high quality with day/night and defined visual checks of masks, actor visibility, activation affordance and return. Capture 320/390 px and short landscape views, zoomed/keyboard states, physical device performance versus baseline. |

The width change adds 20 columns in the proposed catalogue. Ground chunks stay bounded
by the view and cache, with the same projection origin. Audit anchoring, camera limits,
minimap aspect ratio, broadphase/blocked-grid dimensions, key/version selection and
rejoin of extant coordinates. The server collision module publishes `SCENE` from
`id:version`, the client supplies the same identity via [`useWorldSession`](../../../../apps/web/src/features/world/useWorldSession.ts)
and the [router](../../../../apps/api/src/domains/world/router.py) rejects a scene
mismatch. Refresh the immutable scene and server copy together and prove the
versioned Redis rejoin/reset for stale clients in both directions. The geometry
preserves valid old coordinates. Keeping those positions across a scene-version
change also requires testing the persistence protocol. Keep route IDs, private home
rules and neighboring activities stable.

## Leaving and re-entering

The world shows shared scenery and ordinary consensual presence. Proximity confers
no practice participation, audio, captions, titles, settings, progress or spending access.
Keep existing peer block/consent boundaries. There are no recruited human partners,
open voice rooms or continuously simulated NPCs in the first release.

Preparation stays editable on tab/panel transitions as specified for the [workspace](03-language-design.md#one-workspace-on-two-surfaces).
Walking away from a marker before activation cancels the approach. Closing/sliding out
of the private host during Live invokes the native departure confirmation and orderly
Pause. Background/browser loss tears down owned media best effort and reconnect
reconciles SQL authority. The person's Stop is the end of practice. A written
in-flight request follows native cancellation/join when the owning page departs.
Acknowledged evidence, eligible draft and history remain available from the classic
entry under effective retention and account permissions. On coming back, show the
same active/paused attempt by identity. Resume or start is deliberate; arrival,
remount and an audio route returning do not open a microphone.
