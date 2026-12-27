# ADR-426: The 3D companions play a theatre, written once for every body

**Status:** Accepted, 2026-12-20. Owner requests: « la base actuelle est bien mais était trop statique.
Egalement chaque avatar doit être vivant et drôle et créer un lien d'attachement avec l'utilisateur. Il
doit être réactif aux actions de l'utilisateur. Il doit y avoir des petites scènes drôles, amusantes,
distrayantes ou simplement illustrant la vie autonome de l'assistant. Chaque animation s'appliquera à
tous les avatars (attention certains n'ont pas de pieds et/ou pas de mains) »; then, of a second mock-up,
« les membres s'étirent, la tete se décolle, les membres de desolidarisent... c'est encore pire
qu'avant »; then, of the third, « Là c'est très bien ! […] tu peux intégrer […] créer tous les autres
modèles 2D en 3D (version masculin et féminin) + leurs animations »; and, the next day, « BIP n'a pas
son équivalent féminin ? ».

Completes [ADR-425](ADR-425-A-Companion-Can-Be-A-Real-3D-Model-Read-From-The-Same-Rig.md), whose phase 2
it is. Applies [ADR-294](ADR-294-A-Face-That-Never-Plays-The-Same-Twice.md) (one rig, one clock, no
claim without evidence) and [ADR-240](ADR-240-expressive-eyes-widget.md) (the widget is the person's).

Technical document: [COMPANION_3D.md](../technical/COMPANION_3D.md).

## Context

ADR-425 gave the companion a real body and left it the movements of a drawing. The rig moves a face; a
drawing tears when a limb goes far, so the rig never asks a limb to go far. A body in 3D can walk away
from its place, turn its back, hold a thing, be picked up.

Three mock-ups came before any code, outside the repository. The second one is the reason of half of
this decision. Its collisions had been removed by letting limbs slide out of their joints: the check
said « no limb deformed » because it looked at each part alone, and the owner saw a puppet coming apart.
What the eye forgives is the opposite of what was measured: a hand that stops before the belly is
natural, a forearm that leaves its elbow is not.

There were also nine bodies to serve, in two versions: robots, a butler, round spirits without elbows,
a cloud and a planet without limbs, a screen on its stand.

## Decision

**1. The theatre stands on the rig, and never beside it.** The rig keeps the face, the breath, the
weather, the voice and the only clock. A scene adds numbers to the body: where it goes, how it leans,
what its arms do, where it looks. When it needs an expression the rig lends the face (`lendFace`) and
takes it back with whatever the page said meanwhile. When one of the rig's little scenes is due, the
writer may play one of the theatre's instead (`takesTurn`): one turn, one clock for both.

**2. A jointed toy.** Every part is rigid, and every joint is one point that both of its parts share.
Nothing stretches and nothing comes apart, by construction: a frame can only turn and move. The one play
allowed is a part that sinks INTO its neighbour, a leg or a neck, never out of it. A soft body swells and
squashes as a whole.

**3. Nothing goes through anything, and never at the price of a stretch.** Each body is published with
the volumes of its head, its trunk and its feet. An arm of constant length turns around them and stops
before it would cross one. What it cannot reach stays out of reach, and the scene is the one that
adapts: the companion bends down to its straw, and Puce, its tiny partner, brings the barbell.

**4. A scene is written once.** It speaks of places (the eyes, the belly, the top, what stands in front
of the chest) as they are on BIP, and the stage brings each one to the same place of whoever plays it.
Each body has a card, read on its own model: where its joints are, how far its head turns alone, whether
it has hands, what it does instead. A family may play a few numbers differently, and each body has one
scene of its own.

**5. A director, and no surprise at work.** A scene begins on an occasion: a quiet moment, a message
that leaves, an action that was really accomplished, the person coming back, a hand. It is played when
its story can be seen from where the companion stands, never twice in a row, and it is cut the moment
the page needs the face: the person types, LIA works, an answer is written or spoken. The person sets
how playful it is (discreet, lively, theatrical), and reduced motion plays nothing at all.

**6. The hand is answered.** Stroked, poked, picked up, shaken, put down, met when it holds out its own.
The page's own drag still moves the widget; the theatre only answers to it. The keyboard pokes it too.

**7. What it remembers is the device's.** A count of kind gestures, beside the widget's size and place in
the browser's storage. It is never the account's, never sent, never reproached; it makes the companion
hold out its hand more often.

**8. A gate measures what the eye sees.** Every scene, its mirror and a session of the hand are played
by every published body on the very matrices that are drawn: the opening of each joint, the length of
each limb, what goes into what, the floor, the slides, the jerks. A joint that opens is refused, whatever
the beauty of the scene. It does not replace looking: each scene was read in dense sheets first.

**9. Every drawn companion has its 3D one, in two bodies.** `boulon3d`, `oscar3d`, `moss3d`, `lumen3d`,
`spirit3d`, `nimbo3d` and `orbit3d` join `bip3d`, each in a feminine and a masculine body, and six screens
share one stand. BIP's « one body for both genders » (ADR-425, decision 1) is superseded. The drawn
companions stay, beside them; removing them is a decision the owner keeps.

## Consequences

- A movement written for the rig still reaches every companion. A scene written for the theatre reaches
  every 3D body, and a new body plays the whole repertoire the day its model and its card exist.
- BIP keeps its mouth of one stroke that never opens; the others wear the sculpted mouth of their
  drawings. The rule of the brows holds for all, and now counts the lashes.
- The scenes' own things are one file, fetched a few seconds after the page when the companion plays
  scenes by itself, or when a hand touches it. The life of a companion is fetched apart, and only by the
  floating one: a portrait or a preview has none.
- The public presentation page tells it by a film shot from the application's own models
  ([ADR-330](ADR-330-Landing-Media-Served-Without-Runtime-Work.md), amendment of 2026-12-20).
- No model is called and nothing is billed: it is drawing.
- What it costs on one machine is in the technical document. A real phone has still not been measured.

## Rejected

- **Limbs that give way to avoid a crossing.** Shown, and refused by the owner.
- **Movements recorded in Blender for each body.** Seventeen bodies times twenty scenes to keep alike, and
  a recording can neither follow a pointer nor be cut in the middle.
- **A physics engine.** It would decide the acting; a joke is a matter of timing.
- **A scene for each companion.** One repertoire that every body plays its own way is what makes them a
  company.
- **Scores on the account.** A caress is not data for a server.
- **A second clock for the theatre.** Two loops sample one movement at two instants: that was the stutter
  of the first comparison video (ADR-425).

## Amendment 2026-12-22 — a body has weight, and the faces on skin are drawn again

Owner, of the company as it stood: « Affiner la modélisation des modèle, rendre les animations plus
fluides et plus réalistes, un retravail sur les yeux et les bouches ca c'est du concret ! ». Two things
had been shown first and refused: a studio light with cast shadows (« un détail insignifiant que personne
ne verrait ») and a sculpted, realistic face (« atroce et non naturel »).

**10. What a muscle gives has a mass to move** (`theatre/weight.ts`). A scene still writes numbers, and
the body no longer shows them raw: every number a muscle gives is a mass on a damped spring that follows
what it is asked. No part changes speed at once, what is heavy answers later than what is light, and what
is stopped dead goes a little past its mark. A scene is written in advance, so each mass is asked a
little ahead of time, by its own lateness, and a written beat still falls on its beat: only what no body
could do is lost. A step is taken at once, a turn counts by what is left of it, and who makes an entrance
is where it comes from already. Where the body stands is not weighed, a hop is a throw; nor is its face.
What a scene moves by itself goes through the same door of the stage (`weighed`), Puce first, and a
trunk that begins to bend or to turn leaves its arms and its head behind (`theatre/inertia.ts`).

The cause was measured before the remedy. Over the twenty scenes played by two bodies, a part jumped by
more than five units a second in one picture 669 times. They came from keys written to start at full
speed, from beats faster than any limb, and from Puce changing pose at once. A first guess, that a body
stopped dead at every key, was tried, measured to change nothing, and withdrawn. With the weight, and
four scenes written again for it, they are 168, and the gate still refuses nothing on any body.

**11. A face on skin stays a drawing** (`shaders/skin-face.ts`). Same style and same channels, drawn
again: a pupil that never swallows its iris, a lid that is skin coming down, a mouth that closes on a
point at each corner, teeth that follow the upper lip and none in a round mouth. BIP's glass and the six
screens are untouched.

**12. Once it has left the floor, neither foot carries a body** (`theatre/puppet.ts`), **and its steps
are counted by the second** (`theatre/inertia.ts`). The four scenes written again had been read on BIP.
The same day the twenty were read on every family that plays them, with two measures: what a mass
swallows of what a track writes, and every jump, one by one, with its instant. Two of what they found
were the engine's. A body in the air was still carried by the higher of its two soles: one that turned
with its legs spread went from one to the other in a picture, and Boulon's victory leap went a fifth of
its height aside in three; it is now between the two. And a body that turned faster than feet can step
took its steps by the picture, twenty-nine a second at sixty pictures, on one foot in a picture and on
the other in the next: it trembled. They are counted by the second, with a most (`QUICKEST`), the same at
any picture rate. Feet that no longer step at all were tried first and refused by the gate: they slide.

The rest were the scenes': a place fitted point by point across the relief of a body, where Puce drew
a heart on the glass and went behind the breath on a broad head (one fitted place now holds the breath,
the heart and her way along it); a hand that loosened its hold of the collar for three pictures while
the other took over; a forehead that left at full speed; and seven accents faster than their mass, written wider
or slower. Measured on the seventeen bodies, each in the scenes it plays: 441 jumps of more than five
units a second before, 343 after; without Puce's own leaps, which are throws the floor stops, 150 and
60. What is left is a run on the spot, landings, a hand met, and a clockwork that stops by jerks. By
the count above, on two bodies: 168, then 117.

Consequences:

- The still pictures of the seven characters who wear a face on skin changed, and a published version
  never changes ([ADR-425](ADR-425-A-Companion-Can-Be-A-Real-3D-Model-Read-From-The-Same-Rig.md),
  amendment of 2026-12-20): each took a new one. Oscar's is also a new shape: its free locks stop just
  past the head and end round, and its gloves are smoother.
- A scene keeps its beats within what a mass can follow; the technical document says how fast, and how
  a place that travels is fitted.
- The film of the presentation page was shot again from the new models and the new faces, then once
  more after the twenty scenes were read again; its parts begin when they did.
- A scene is read on every family that plays it: the gate already plays it there, and says nothing of a
  thing that goes behind another.
- What it costs is measured in the technical document. A real phone has still not been measured.

Rejected:

- **Light and shadows.** Refused by the owner as beside the point.
- **A sculpted, realistic face.** Refused on sight.
- **Keys that flow into one another.** Measured: the knocks did not come from there.
- **A new head of hair for Oscar.** Four were tried (flatter ribbons, one sculpted block, ribbons tucked
  into a smooth base, locks melted into one field), each worse than the published one.
- **A tighter gate.** The person's hand shaking a body is what its `jump` and `jerk` are set by.
- **A body that no longer steps when it turns too fast.** It spins on its soles, and the gate refuses a
  foot that slides.
