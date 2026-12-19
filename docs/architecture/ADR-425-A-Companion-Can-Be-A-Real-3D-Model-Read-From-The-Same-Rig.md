# ADR-425: A companion can be a real 3D model, read from the same rig

**Status:** Accepted, 2026-12-19. Owner requests of that night: « ne pas remplacer mais créer un nouvel
avatar BIP 3D (qui sera le même pour la version masculine et la version féminine). Au fur et à mesure
nous modéliserons tous les autres modèles d'avatar », « nous allons pour le moment conserver tous les
mouvements de base pour animer le modèle 3D mais nous allons ensuite créer un second "moteur"
d'animations […] plus ambitieuses », « il faut en effet modéliser en 3D la couronne de glace, le
parapluie et les autres accessoires et animations. La lune peut elle peut être rester en 2D », and
« je ne veux pas de bouche ouverte ! juste un trait expressif ».

Applies [ADR-240](ADR-240-expressive-eyes-widget.md) (the widget and its surfaces) and
[ADR-294](ADR-294-A-Face-That-Never-Plays-The-Same-Twice.md) (one rig, one motion owner, weather that
happens around the face). Stands beside
[ADR-340](ADR-340-Native-Avatar-Volume-From-Reviewed-Offline-Art.md), whose reliefs keep serving the
drawn companions.

Technical document: [COMPANION_3D.md](../technical/COMPANION_3D.md).

## Context

The drawn companions are reviewed pictures given a bounded relief (ADR-340). A picture tears when a limb
turns too far, so the movements the owner had in mind were reduced, and some were withdrawn. A model has
no such limit.

A first study, the same night, answered the two questions that came before any code. Production runs on
a Raspberry Pi, but the Pi only serves files: the drawing is done by the visitor's device. And real 3D
costs that device less than the relief, because the relief rewrites dozens of page elements at every
frame while a model is one picture.

## Decision

**1. One more companion, not a replacement.** `bip3d` is a style of its own, beside `bip`, with one body
for both genders. The drawn Bip stays the default of the application. The public home page presents the
3D one (owner, the same night).

**2. The rig stays the only engine, and its reader becomes an interface.** `rig/writer.ts` is what shows
a frame of channels. The drawn companions have their writer (`rig/apply.ts`), a 3D companion has another
(`model/writer.ts`). Nothing in the rig knows which one listens, so every mood, gesture, weather scene
and spoken word works on both, at the same instant. There is no second clock: the writer is called by
`rig/scheduler.ts` and draws at most one picture for each call.

**3. The companion is one picture.** Body, face, garments, weather and signs are drawn together, so a
flake passes behind the head or in front of it and the crown surrounds the skull. The page keeps the one
transform that carries the whole body, the shadow on the ground, and the moon, which stays a 2D picture
behind. The sky is drawn through the inverse of that transform, so that it does not hop with the body.

**4. The face is a drawing on glass, held by two owner rules.** It is computed for each point of the
screen, never a texture. A brow never touches its eye, whatever the rig asks. The mouth is **one stroke
that never opens**: it bends, folds, lengthens and shortens, and what the rig parts, it bends further.

**5. Every channel of the rig is read, or declared unread with its reason.** A test walks the table of
channels and requires each one to change the picture. Without it, a movement added for the drawn
companions would be silently missing in 3D.

**6. WebGL 1, two small programs and no 3D library.** The shapes are written by scripts run in Blender,
kept in the repository, and published as two binary files the graphics card reads as they are. The
accessories are a file apart, fetched when a sky or a sign first needs them. The code itself is fetched
by the first page that shows a 3D companion.

**7. Something always shows.** A still picture of the model is in the first HTML; a portrait painted once
stands over it; the living model over both. No graphics card, a lost context or a missing file goes back
one step. A missing file is asked for again later, never at every frame.

**8. One graphics context for all the still portraits of a page.** A browser keeps about sixteen alive,
and a conversation shows as many faces as it has answers.

## Consequences

- A gesture written for the drawn companions reaches the 3D one without a line, and the reverse is not
  true: what a drawing cannot do belongs to the second engine, not to this rig.
- The canvas grows for a weather and shrinks back. A suite checks that nothing is ever cut.
- The home page's titles and companion move on the video's beat. That driver restyled the whole page at
  every frame, which the owner saw on the 3D companion first; it is corrected in
  [ADR-330](ADR-330-Landing-Media-Served-Without-Runtime-Work.md) (amendment 2026-12-19), for both.
- Measured costs, one machine, are in the technical document. A real phone remains to be measured.
- The next characters share everything but their shape, their pose and their face.
- Phase 2, the second engine, is the owner's next request. The old rendering goes when every companion
  has moved.

## Rejected

- **Replacing Bip.** The owner asked for a test beside it.
- **A 3D library (three.js) and a standard file (glTF).** Many times the code for one rigid character, and
  a face that would still have to be written by hand.
- **A face in HTML over the canvas**, as the drawn companions have. Two pictures that move at the same
  time are never quite in step, and nothing can pass between the glass and the eyes.
- **A loop of its own for the canvas.** Two loops sample the same movement at two instants: that was the
  stutter of the first comparison video.
- **One context per portrait.** The browser drops the oldest ones past its limit, in silence.
- **A turntable video or a strip of pictures.** It plays; it does not act, look, speak or dress for the
  weather.
- **An opening mouth**, modelled first and withdrawn by the owner.
