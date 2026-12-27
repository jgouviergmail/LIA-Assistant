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
for both genders. The drawn Bip stays the default of the application (until the amendment of
2026-12-19 below). The public home page presents the 3D one (owner, the same night).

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

## Amendment 2026-12-19 — Bip 3D becomes the default of the application

The same evening, once an avatar campaign had selected Bip 3D for every browser of the production
deployment ([ADR-342](ADR-342-Opt-In-Runtime-Avatar-Preference-Campaigns.md), amendment of
2026-12-19), the owner wrote: « les installations neuves devront avec BIP 3D par défaut ».

1. **`DEFAULT_EYE_STYLE` is `bip3d`** (`eyes/eye-styles.ts`). It is the avatar of a browser that has
   saved no preference: a new installation, a new device. The drawn Bip stays in the catalogue.
2. **A saved choice is kept.** The browser writes its preferences at the first change of size, place,
   visibility or style, and writes the style with them, so whoever changed anything keeps the avatar
   they had. A browser that never changed anything has nothing saved: after the update it meets
   Bip 3D, on an installation that existed before as on a new one.
3. **A retired style falls back to the default**, as the retirement of Smiley decided, so now to
   Bip 3D.
4. **A campaign that names no style still selects the drawn Bip** (`UNNAMED_ROLLOUT_STYLE` in
   `lib/runtime-ui.ts`): what a published campaign means does not move with the default.

What it costs a new device: its first page that shows the companion fetches the 3D code, the body and
the still picture, and the accessories when a sky or a sign first needs them; without a graphics card
the still picture stays (decision 7). A real phone has still not been measured.

## Amendment 2026-12-20 — every companion has its model, and BIP two bodies

Of the theatre's third mock-up the owner wrote « tu peux intégrer […] créer tous les autres modèles 2D en
3D (version masculin et féminin) », and the next day « BIP n'a pas son équivalent féminin ? ».

1. **Decision 1's « one body for both genders » is superseded** by
   [ADR-426](ADR-426-The-3D-Companions-Play-A-Theatre-Written-Once-For-Every-Body.md) (decision 9):
   `bip3d` has a feminine and a masculine body, as the seven companions that joined it; the six screens
   share one stand. Each model has a folder by version (`bip3d/v2`: `<gender>.bin`, `<gender>.webp`,
   `<gender>-garments.bin`), and what they all share is `props3d/v1` (`weather.bin`, `theatre.bin`).
   `bip3d/v1` is withdrawn: a new shape takes a new version (decision 6).
2. **Still two programs** (decision 6): one for the body, one for everything around it, whatever the
   number of files of props. It holds the paints of `MOST_PROP_MATERIALS` materials (`gpu.ts`), and a
   suite holds every published file to it.
3. **The page is never kept waiting for the graphics card.** A card takes up to half a second to make
   the program of a body: measured on five companions that day, the chat page waited 144 to 598 ms at
   each birth. Where the browser can (`KHR_parallel_shader_compile`, asked for before the program is
   made, or it is ignored), the card makes it beside the page and is asked at each frame whether it is
   done (`whenMade`). Meanwhile the still picture stays (decision 7), the portraits wait for their
   studio, and a scene waits for what it brings. Afterwards no call to the card lasted more than 3 ms. A
   browser without that extension waits as it always did.
4. The mouth of decision 4 stays BIP's; the others wear the sculpted mouths of their drawings. The rule
   of the brows holds for all, and counts the lashes of the feminine faces.
5. **A cheek never takes the look away.** Of BIP smiling, the owner wrote « lorsque grand sourire et
   yeux plissés, les pupilles deviennent transparentes »: its glass faded the iris and the pupil as the
   cheek rose, and a smile held them half drawn. A cheek alone never closes an eye, so whatever its
   height the look stays whole in what the lids leave; only an upper lid almost down takes it away,
   for a closed eye to be a line. One rule for the glass and the skin (`lookShown`,
   `model/shaders/body.ts`); the skin had kept a smaller threshold that emptied the eyes at the height
   of a triumph.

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
