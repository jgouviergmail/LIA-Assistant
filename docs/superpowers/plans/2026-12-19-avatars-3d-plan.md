# Avatars en 3D réelle — plan (19/12/2026)

## Reprendre

Lire ce fichier, puis l'ADR-425. L'état exact est dans le **Journal**, en bas.

## Décisions du propriétaire

1. On ne remplace rien : on **ajoute** un avatar « BIP 3D », le même pour la version masculine et la version féminine. Les autres avatars suivront un par un.
2. **Phase 1** : tous les mouvements de base du moteur actuel animent le modèle 3D, sans en retirer un seul.
3. Les accessoires et leurs animations deviennent de vrais objets 3D : couronne de glace, parapluie, écharpe, éventail, nuages, pluie, neige, vent, brouillard, soleil, goutte, larme, étincelle, signes au-dessus de la tête. **La lune reste en 2D**, derrière l'avatar.
4. **Phase 2** : un second moteur d'animations, propre aux modèles 3D, avec des mouvements et des interactions plus ambitieux.
5. Quand tous les avatars seront migrés, l'ancien rendu et ses animations seront supprimés.
6. **La page d'accueil publique présente BIP 3D** (19/12, 03:05). Dans l'application, BIP en 2D est resté l'avatar par défaut jusqu'au 19/12, 22:41 : depuis, **BIP 3D est l'avatar par défaut** (« les installations neuves devront avec BIP 3D par défaut », amendement de l'ADR-425) ; un choix enregistré est gardé.
7. **La bouche ne s'ouvre jamais** (19/12, 03:21) : « juste un trait expressif », courbé, plié, droit.
8. Le développement lit ses vidéos d'accueil sur GitHub, comme la production (19/12, 03:09).
9. **Troisième maquette acceptée** (19/12, 19:31) : « Là c'est très bien ! […] tu peux intégrer […] créer tous les autres modèles 2D en 3D (version masculin et féminin) + leurs animations […] Garde bien cette exigence sur la qualité ». Bip reste le même pour les deux genres (décision 1).
10. **Le petit film est gardé** pour illustrer, sur la page d'accueil, un nouveau chapitre sur les animations dans LIA. Copie à ne jamais réécrire : `exports/bip-3d/film-valide-2026-12-19/`.

## Architecture (phase 1)

- `createEyeRig` reste le **seul** moteur : il produit les canaux, comme aujourd'hui. Seul change celui qui les lit.
- Un troisième type de rendu, `model`, à côté de `rig` et `hybrid` (`eye-styles.ts`). Il a son composant, son écrivain et son canevas, dans `apps/web/src/components/eyes/model/`. Aucun morceau de visage en HTML : le visage est dessiné par la carte graphique.
- Un seul dessin par image, sur l'horloge du moteur (`rig/scheduler.ts`). Aucune deuxième boucle.
- Le ciel et les particules vivent dans la même scène : un flocon passe derrière la tête ou devant, la couronne entoure le crâne, le parapluie est tenu à la main.
- Portraits fixes de la discussion : un seul contexte graphique pour toute la page, qui peint chaque portrait une fois.
- Sans carte graphique, pendant le chargement ou contexte perdu : une image fixe du modèle, au même cadrage.

## Phase 2 — exécution (accord du 19/12, 19:31)

**Où travailler.** La release 7.1.0 se prépare dans le même arbre (une autre session) : tant que son commit n'est pas fait, rien n'est écrit dans `apps/` ni `scripts/`. L'atelier est `exports/avatars-3d/atelier/` (hors git, durable), rangé comme il sera porté :

- `assets/` → `scripts/assets/companions/` et `scripts/assets/export_companion.py` (modèles, Blender 5.3 en arrière-plan) ;
- `model/` → `apps/web/src/components/eyes/model/` (copie de travail, l'alias du banc la met à la place de l'originale) ;
- `lab/` → bancs (photos, planches, contrôle) ; les sorties lourdes vont dans le bac à sable de la session.

**Références** : les dessins d'origine en 1254 pixels (`C:\Users\jgouv\.codex\generated_images`, noms dans chaque `apps/web/public/avatars/*/manifest.json`), recopiés dans `atelier/refs/`. Dans un dessin, 1 unité = 414 pixels ; Boulon et les versions féminines les plus hautes sont réduits de 6 % pour tenir dans le cadre, tous ont les pieds sur le même sol.

| Lot | Contenu | Fini quand |
|---|---|---|
| M1 | Boîte à outils de sculpture (champs de distance, `openvdb`), export commun, format de fichier v2 (coordonnées, teinte, usure par sommet ; volumes et fiche de l'avatar dans l'en-tête) | Bip ré-exporté (v2, avec ses trois retouches) identique à l'œil |
| M2 | Boulon, Oscar, Mousse, Lumo, Esprit de LIA, Nimbo, Orbit : masculin et féminin | chaque modèle comparé à son dessin, de face, de trois quarts, de profil et de dos |
| M3 | L'écran et ses six visages | les six visages comparés à ceux d'aujourd'hui |
| R1 | Rendu : matières (vernis, métal, peau, cheveux, tissu, satin, gelée, nacre, nuage, planète, anneau lumineux, dalle), visages de peau et d'écran, bouche sculptée avec dents et langue (la règle du trait unique ne vaut que pour Bip) | planches d'expressions, sourcils jamais sur les yeux, au pixel |
| R2 | Accessoires et météo posés sur chaque corps (couronne, écharpe, parapluie, éventail, chapeaux) | planche météo par avatar |
| I1 | Moteur : squelette articulé, bras, volumes, façons de bouger, fusion avec `createEyeRig`, porte de qualité en test | 0 refus, toutes scènes, tous avatars, deux genres |
| I2 | Gestes de la personne (caresse, pichenette, porté, secoué, lâché) sans casser le déplacement du compagnon | parcours navigateur, souris et doigt |
| I3 | Réactions à ce que fait LIA, metteur en scène, réglage discret / vivant / théâtral, attachement | jamais pendant l'écriture, la lecture ou la voix |
| I4 | Scènes communes et propres à chaque famille, Puce | planches serrées de chaque scène |
| U1 | Réglages (choix des avatars 3D), textes et FAQ en six langues | parcours et captures téléphone, bureau, clair, sombre |
| U2 | Chapitre de l'accueil avec le film (sans mots dans l'image, légendes de la page en six langues) | parcours de l'accueil |
| D | ADR, `COMPANION_3D.md`, cartes, CHANGELOG ; portes ; revue à froid | portes vertes |

Identifiants : un style par avatar, suffixe `3d` comme `bip3d` (`boulon3d`, `oscar3d`, `moss3d`, `lumen3d`, `spirit3d`, `nimbo3d`, `orbit3d`, et `cozmo3d`, `capsules3d`, `billes3d`, `amande3d`, `traits3d`, `anneaux3d` pour l'écran). Les dessins restent ; leur retrait (décision 5) se demandera une fois les modèles vus.

## Phase 2 — conception (acceptée le 19/12 au soir)

Demande : « la base actuelle est bien mais était trop statique […] vivant et drôle et créer un lien d'attachement […] réactif aux actions de l'utilisateur […] des petites scènes drôles, amusantes, distrayantes ou simplement illustrant la vie autonome […] Chaque animation s'appliquera à tous les avatars (attention certains n'ont pas de pieds et/ou pas de mains) » ; « tout est permis ».

Retours du propriétaire (19/12) :

- première maquette, 15 h : « c'est très bien bravo ! mais attention aux collisions de membres mal gérées, attention à la déformation des membres » ; la tête à 180° lui plaît, « comme c'est un robot » ; vérifier que tout se décline sur les avatars 2D existants et, si besoin, des catégories avec quelques animations propres ;
- deuxième maquette, 16 h : **refusée**. « la vidéo avec BIP c'est N'IMPORTE QUOI. les membres s'étirent, la tête se décolle, les membres se désolidarisent... c'est encore pire qu'avant ». Cause : l'avant-bras coulissait hors du coude, la tête montait sur son cou, les pieds bougeaient sans leur jambe. J'avais supprimé des croisements, dont certains ne se voyaient pas, au prix d'étirements que tout le monde voit.

Maquette jetable (troisième version), à ouvrir avant de coder : `exports/bip-3d/LIA_petit_theatre.html` (jouable, neuf avatars, le répertoire complet y est écrit) et `.mp4` ; ses sources, hors git, dans `exports/bip-3d/theatre-maquette/` (mode d'emploi en tête de `build.sh`) : squelette `src/puppet.ts`, bras `src/arms.ts`, façons de bouger `src/moves.ts`, volumes `src/solid.ts`, fiches des avatars `src/anatomy.ts`, acteur `src/actor.ts`, gestes de la personne `src/hands.ts`, scènes `src/scenes-*.ts`, accessoires `theatre_props.py`, mannequins `cast_models.py`, contrôle `bench.mjs check`.

**Principes proposés**

1. Le nouveau moteur se pose SUR l'ancien : `createEyeRig` garde le visage, la respiration et la météo ; une scène ajoute des pistes (corps entier, tête, membres, regard, objets) lues sur la même horloge, et se fond dans la pose suivante quand on la coupe.
2. **Un jouet articulé.** Chaque pièce est rigide, et chaque articulation est UN point commun aux deux pièces qu'elle relie : rien ne s'étire, rien ne se décolle. Seul jeu permis : une pièce s'enfonce dans sa voisine (jambes 0,07 unité, cou 0,05), jamais l'inverse. Pour pencher, il bascule sur un pied et l'autre quitte le sol ; pour se déplacer, il sautille ; les grandes inclinaisons viennent du corps entier, la tête de Bip n'y ajoute que 13° de côté et 10° en avant (elle tourne librement sur elle-même). Un corps mou s'écrase un peu, pas ses membres.
3. **Rien ne traverse rien, mais jamais au prix d'un étirement.** Chaque modèle est livré avec le volume de sa tête, de son corps et de ses pieds (grille de distances mesurée à l'export). Un bras a une longueur fixe : il contourne le corps et s'arrête avant de le croiser. Ce qu'il n'atteint pas reste hors de portée, et c'est la scène qui s'adapte : il se penche, l'objet est posé au sol, ou Puce l'apporte.
4. **Une porte de qualité qui mesure ce que l'œil voit** : par scène et par avatar, sur les matrices mêmes qui sont dessinées, l'ouverture de chaque articulation, la longueur de chaque pièce, les croisements, le sol, les glissades et les à-coups. Elle ne remplace pas le regard : toute scène est regardée en planches serrées, articulations agrandies, avant d'être montrée.
5. **Des règles de jeu.** Bras et jambes jouent dans le plan de l'image : un membre pointé vers la personne paraît détaché même quand il ne l'est pas. Un bras levé est du côté dont la tête s'écarte. Tout geste prend son élan et s'amortit.
6. **Ce qu'une main tient est attaché à cette main** ; sans main, l'objet flotte au même endroit. Les places sont données sur Bip et transposées aux repères de chaque corps (ventre, bouche, yeux, sourcils, sommet).
7. **Une fiche par avatar** : ses articulations, jusqu'où tourne la tête seule (ce qu'elle ne peut pas, le corps le fait), matière, appuis, bras, comment il tient, range un message et tape cinq.
8. Un second personnage, **Puce** (une puce électronique), porte les gags à deux et agit pour ceux dont les bras sont trop courts ou absents.
9. Un metteur en scène choisit : humeur, heure, météo, place libre autour de l'avatar, jamais l'une des dernières scènes ; jamais pendant l'écriture, la lecture d'une réponse ou la voix. Un geste de la personne coupe tout, aussitôt.
10. L'attachement ne reproche jamais une absence. Ce que l'avatar retient reste dans le navigateur ; aucun appel de modèle.

**Les familles** (lues sur les images livrées, versions masculine et féminine : mêmes articulations, le nœud des secondes bouge comme un chapeau). Six avatars sur neuf n'ont pas de cou.

| Famille | Ne peut pas | Fait à la place | Animations propres |
|---|---|---|---|
| Robots : Bip, Boulon | joindre les mains, toucher le sommet de sa tête ; Boulon n'a pas de cou | ils se penchent, se dandinent, sautillent ; Bip tourne la tête à 180°, Boulon pivote sur ses pieds | batterie à plat, ressort à remonter (faits) ; la pièce en trop, la panne qui passe d'une tape |
| Majordome : Oscar | la tête à 180° (humain), s'allonger | demi-tour complet, il se penche | nœud papillon volé (fait) ; plateau d'argent, gant blanc |
| Petits esprits : Mousse, Lumo, Esprit de LIA | saisir, tourner la tête seule ; l'Esprit n'a pas de pieds | l'objet flotte contre lui, il salue du front, son corps moelleux rebondit un peu | coup de soif (fait) ; rebondir, avaler un objet, fleurir |
| Flottants : Nimbo, Orbit | tout geste de bras ou de jambe | l'objet flotte ou se pose sur l'anneau, le corps roule | cœur gros, manège (faits) ; formes de nuage, objets en orbite |
| Écran : les six visages | tout geste de bras ou de jambe | il sautille sur son pied, monte, pivote | écran de veille (fait) ; visage hors du cadre, mire |

**Mesuré sur la maquette** (`bench.mjs check` : 14 scènes et réactions, plus une séance de gestes de la main — caresse, pichenettes, porté, secoué, lâché — × 9 avatars = 135 passages ; Bip mesure 2,17 unités de haut)

- Deuxième maquette relue avec ce contrôle : les 14 scènes de Bip refusées ; avant-bras sorti de 0,34 (les trois quarts de son bras), tête à 0,30 de son cou, jambes à 0,32 de leurs hanches. Le contrôle d'alors annonçait « aucun membre déformé » : il regardait chaque pièce seule, jamais les articulations.
- Troisième maquette : aucun refus ; articulations et longueurs inchangées (écart inférieur à 0,001) ; un bras ne croise rien de plus de 0,005, hors de ce qui passe sous le menton, admis parce que la tête le cache ; aucun pied sous le sol de plus de 0,001. Les seuils d'articulation et de longueur sont stricts (0,002) ; ceux de vitesse et de geste arrêté ont été fixés après avoir regardé les scènes.
- Chaque scène coupée par la main sur les neuf corps : aucune erreur. 60 images par seconde (Chrome, carte RTX 4090) ; jamais mesuré sur un vrai téléphone.

**Appris sur la maquette**

- La caméra actuelle coupe ce qui approche à moins de 2,86 unités (`w.y * .35 * k`, `shaders/studio.ts`) : à assouplir avant « La vitre ».
- Les bras de Bip ne passent ni devant son ventre ni au-dessus de sa tête : pas de mains jointes, de bras croisés ni de main sur le cœur. C'est devenu un ressort comique : il ne peut pas se gratter, il descend boire à la paille (la bouche ne s'ouvre jamais), Puce porte l'haltère à sa place.
- La tête de Bip est une coque creuse qui couvre ses épaules au repos. Ce croisement-là est normal et ne se voit pas : ne jamais déplacer une pièce pour le « corriger ». Son volume doit être rempli à l'export, sinon l'intérieur compte pour du vide.
- Le modèle livré en phase 1 demande trois retouches avant les grands gestes, faites dans `refine_model.py` et à porter dans `scripts/assets/bip3d/` : une boule bleue dans chaque épaule, l'ombre du torse et du dessous de la tête, le blanc qui perçait aux talons.
- Un objet se lit à la taille réelle de l'avatar à partir de 1,5 fois sa taille « juste » ; la vapeur et la poussière blanches ne se voient pas en thème clair.

**Lots** : (1) le moteur, le squelette articulé, sa porte de qualité, les retouches du modèle et les gestes de la personne ; (2) les réactions à ce que fait LIA ; (3) les scènes communes et celle de Bip ; (4) l'attachement, le réglage discret / vivant / théâtral, la FAQ et les documents. Estimation d'avant cette troisième version : environ 9 h 30 en tout, rapportées au fil (ADR-422) ; à revoir au moment de l'accord. Les scènes propres aux autres familles arrivent avec la modélisation de chaque avatar, qui n'est pas comptée ici.

## Fichiers livrés

- `apps/web/public/avatars/bip3d/v1/` : le modèle, les accessoires, l'image fixe et le manifeste.
- `scripts/assets/bip3d/` : les scripts Blender qui les fabriquent.

## Pièges connus

- `exports/bip-3d/BIP.blend` est la version du **propriétaire** : ne jamais l'écraser.
- La saccade vue sur la vidéo de comparaison venait du banc (courbes à 15 images par seconde, deux boucles, images perdues à l'enregistrement), pas du modèle.
- Le propriétaire a fait retirer les tours complets, les saltos et la gigue le 08/11 (rendu « amateur » sur le relief). Ils relèvent de la phase 2, et se demandent.

## Journal

- 19/12 01:45 — accessoires actuels recensés, modélisation des accessoires commencée.
- 19/12 02:50 — **rendu branché sur le moteur, accessoires faits, tests verts** (6 495 dans la zone, types et style propres).
  - Code : `apps/web/src/components/eyes/model/` (composant `ModelCompanion.tsx`, lecteur du moteur `writer.ts`, peintres `live-painter.ts` et `portrait-painter.ts`, scène météo dans `scene/`, matières dans `shaders/`). Le moteur a gagné une interface commune, `rig/writer.ts`, et `rig/channel-publisher.ts`.
  - Fabrication : `scripts/assets/export_bip3d.py` (Blender, 11 s) → `model.bin` et `props.bin` ; `still.webp` peinte par l'application ; `scripts/assets/package_model_art.mjs` écrit le manifeste.
  - Mesuré (Chrome, carte RTX 4090, taille xl) : au repos 24 ms de travail par seconde contre 123 pour BIP 2D ; sous la pluie 39 contre 206 ; processeur quatre fois plus lent, sous la pluie : 60 images par seconde sans un trou, contre 31. Écart entre deux images : 16,7 ms au plus 16,9.
  - Choix à dire au propriétaire : le parapluie sort du couvercle bleu (BIP est un robot), ses bras gardent donc tous leurs mouvements ; l'éventail est tenu à la main droite, bras levé.
- 19/12 04:15 — **phase 1 terminée**, non commitée.
  - Saut en musique : ce n'était pas la 3D. Le pilote du battement écrivait ses valeurs sur la racine de la page, qui recalculait le style de ses 9 379 éléments à chaque image : 10 images par seconde, en 2D comme en 3D. Il écrit maintenant sur chaque élément qui bat (`BEATING`, `lib/landing/beat-sync.ts`) : 60 images par seconde, écart maximal 17 ms, en 1920 comme en 5120 de large (amendement de l'ADR-330).
  - Bouche : un seul trait, prouvé au pixel sur 180 images (aucun pixel entouré), sourcils à distance des yeux sur les mêmes images.
  - Relecture à froid : un fichier de formes qui ne répond pas était redemandé à chaque image ; il l'est au plus toutes les 30 secondes.
  - Parcours : 237 passés sur les avatars, les réglages, la discussion et l'accueil, plus les 24 du modèle, de l'avatar par défaut et de la vidéo.
  - Documents : ADR-425, `docs/technical/COMPANION_3D.md`, amendement ADR-330, FAQ et cartes en six langues.
- 19/12 14:45 — **phase 2 : proposition montrée au propriétaire**, sous forme de maquette jouable (13 scènes et réactions, trois corps, une planche de douze idées). Rien n'est codé dans LIA. Éprouvé sur la maquette : chaque scène coupée par la main dans les trois corps, aucune erreur ; 60 images par seconde, écart maximal 16,9 ms (Chrome, carte RTX 4090).
- 19/12 16:08 — **phase 2 : deuxième maquette**, après le retour du propriétaire : membres annoncés solides, collisions mesurées puis supprimées, huit mannequins taillés sur les avatars 2D, cinq familles, six scènes propres. **Refusée** : membres étirés, tête décollée, jambes détachées.
- 19/12 18:31 — **phase 2 : troisième maquette**. Squelette refait en jouet articulé, toutes les scènes rejouées pour des bras courts, contrôle qui mesure les articulations et les longueurs (135 passages, aucun refus), film regardé de bout en bout en planches (6 images par seconde, puis 3 sur la version livrée). Rien n'est codé dans LIA.
- Reste : l'avis du propriétaire sur cette troisième version, puis son accord sur la phase 2 ; une mesure sur un vrai téléphone.
- 19/12 23:45 — **BIP 3D devient l'avatar par défaut** (décision 6, amendement ADR-425) et **correctif dans `apps/web/src/components/eyes/model/`** : `deferredPainter` (`painter.ts`) reçoit désormais une FABRIQUE (`() => Painter`), construite seulement si le compagnon est encore là — un compagnon démonté avant l'arrivée de son code téléchargeait quand même `model.bin`. `writer.ts` et `__tests__/painters.test.ts` suivent. **Au portage de l'atelier** (`exports/avatars-3d/atelier/model/`, dont `painter.ts` et `writer.ts` sont antérieurs) : fusionner ce correctif, ne pas l'écraser.
- 20/12 — **phase 2 portée dans LIA**, non commitée. Les décisions 1 (« le même pour les deux genres ») et 9 sont
  dépassées : chaque compagnon a son modèle, en féminin et en masculin, BIP compris (« BIP n'a pas son équivalent
  féminin ? ») ; les six écrans partagent un socle. Décision écrite : ADR-426 (le théâtre), amendements ADR-425 et
  ADR-330 ; `docs/technical/COMPANION_3D.md` réécrit. Sauvegarde avant portage :
  `C:\Users\jgouv\LIA-sauvegardes\avant-portage-avatars-3d-2026-12-20`.
  - Film « LIA_petit_theatre » retourné en entier avec les modèles définitifs et publié pour le nouveau chapitre de
    l'accueil (`public/landing/avatars/`, un film pour six langues, image clé au début de chaque partie).
  - Défaut trouvé : un `IntersectionObserver` livre parfois plusieurs franchissements d'un coup ; les lecteurs prenaient
    le premier et un bloc restait invisible (2 visites sur 60) ; `lib/in-view.ts`, 200 sauts sans échec ensuite.
  - La page attendait la carte graphique à la naissance d'un compagnon (144 à 598 ms) : programmes faits à côté de la
    page (`whenMade`), plus aucun appel au-delà de 3 ms.
- 21/12 — retours du propriétaire, corrigés : la fin du film publié était dégradée (WebM à débit moyen : 157 kbit/s pour
  la dernière scène) → WebM à qualité constante, et l'outil refuse une partie sous `LEAST_SSIM` ; « les pupilles
  deviennent transparentes » dans un grand sourire → `lookShown`, une seule règle pour le verre et la peau, la joue ne
  retire plus jamais le regard ; film retourné et republié, copie du propriétaire mise à jour (l'ancienne gardée).
  Vérifié : `task lint:frontend` vert, suite frontale complète verte, 59 parcours du compagnon verts.
- Reste : la décision du propriétaire de retirer, ou non, les avatars dessinés ; une mesure sur un vrai téléphone.
