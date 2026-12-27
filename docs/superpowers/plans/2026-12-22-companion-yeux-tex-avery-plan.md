# Compagnon — des yeux plus expressifs, plus « Tex Avery », sous budget (22/12/2026)

**Statut : APPROUVÉ le 22/12 à 0 h 44 (« ok pour tout, et l'humour noir sans limite »). Les
décisions du § 8 sont prises ; l'exécution suit le Journal (§ 11).**

Demande du propriétaire (22/12, 0 h 13), toujours « un seul programme sur les 2 devices » :
« améliorer le rendu, les animations des yeux et leur nombre et variété, très bien aujourd'hui mais
pas assez expressifs ni assez Tex Avery. La contrainte est vraiment l'optimisation maximale des
ressources pour avoir une chance de faire fonctionner le full duplex sur 1.75C ».

Suite de [la conception des yeux vivants](../specs/2026-12-18-companion-living-eyes-design.md)
(18/12), dont les décisions tiennent. Sujet lié :
[l'étude du full duplex sur la 1.75C](./2026-12-22-companion-full-duplex-175c-etude.md), qui fixe
ce que les yeux doivent laisser au processeur. Architecture :
[COMPANION_FIRMWARE.md](../../technical/COMPANION_FIRMWARE.md).

## 1. Ce qui existe (lu dans le code, 22/12)

- **Le modèle** (`devices/companion/components/eyes_core`) : chaque œil est un rectangle arrondi
  (88 × 120 px au repos, 140 px entre les centres), une paupière haute qui peut pencher, une basse
  qui monte à plat, une courbure de l'œil entier. Pas de pupille. Un reflet blanc en haut à droite
  de chaque œil (dessiné par `display_out/layer_colour`).
- **Le registre, décision du propriétaire du 15/12** (`expr_table.c`) : « des carrés et des
  rectangles, plus ou moins arrondis, écrasés ou étirés, un peu courbés, coupés droit par leurs
  paupières ». Jamais d'amande.
- **Le répertoire** : 22 expressions, 12 mouvements, 57 scènes (22 de repos, 35 réactions et
  battements de conversation) et 9 boucles d'état (`scenes.c` : une scène est une table de pas de
  8 octets), 4 formes de gag (cœur, spirale, goutte, croix : masques de 96 × 96 générés au
  démarrage en 424 ms, 37 Ko de mémoire vive), 3 formes à l'écran au plus.
- **Les décisions du 18/12 qui tiennent** : le jeu est de l'arithmétique de pose, jamais plus de
  pixels (7) ; un budget est un test, et celui des états de conversation ne peut que baisser, les
  ornements coûteux ne jouent jamais pendant qu'on parle (9) ; une blague ne ressemble jamais à un
  état (11). Écartés alors : un second moteur d'animation, le volume, l'ombrage, les effets
  sonores.
- **L'instrument** : `tests/host/test_budget.c` joue chaque film sur un écran de l'hôte et tient
  son coût (contours par seconde, octets, transferts) sous un plafond.

## 2. Ce que coûte le visage (mesuré)

Sur la 1.75C, le soir du 21/12 (journaux série des builds du jour, au repos) : éveillé, le dessin
prend **27,0 % du cœur 1** (72,9 % libres), le cœur 0 est libre à 95,7 %.

| Poste d'une image (moyenne, µs) | Éveillé au repos | Assoupi |
|---|---|---|
| Faire avancer le modèle et les calques (`moved`) | 882 | **790** |
| Préparer les contours (`prepared`) | 854 | 134 |
| Dessiner (`drawn`) | 1 348 | 209 |
| Convertir en pixels (`converted`) | 531 | 86 |
| Confier à l'écran (`handed`) | 525 | 134 |
| Attendre un transfert (`waited`) | 642 | 16 |
| **Image entière (`avg_us`)** | **4 956** | **1 494** |

Mesures du 17-18/12 sur la 1.8 : endormi 9 % du cœur 1, éveillé au repos 19 à 25 %, **en
conversation 30 à 41 %** ; un transfert coûte environ 140 µs de calcul (cinq transactions SPI en
attente active et une en file, `esp_lcd_panel_io_spi.c`), 3 à 6 transferts par image.

Trois constats :

1. **Faire avancer le modèle coûte 0,8 à 0,9 ms par image, même quand les yeux dorment** : environ
   5 % du cœur en permanence, pour un visage qui ne bouge pas. C'est le premier gisement.
2. **Confier une bande à l'écran coûte autant que la convertir** : le second gisement (une
   fenêtre par rectangle au lieu d'une par bande, piste déjà notée le 18/12 et jamais profilée).
3. **Le mouvement continu est ce qui coûte, pas les gags.** Le 17/12, 86 à 98 % des images
   renvoyaient les deux yeux entiers, parce que la respiration et la voix les déplacent d'un quart
   de pixel par image ; la règle du demi-pixel (18/12) en a retiré 21 % pendant que LIA parle et
   30 à 44 % ailleurs, sans changer la cause.

## 3. Pourquoi ce n'est « pas assez Tex Avery » (lu dans le code)

- **Les amplitudes sont sages** : largeur de 0,40 à 1,24 fois le repos, hauteur jusqu'à 1,34
  (« surpris ») ; l'étirement d'un regard rapide plafonne à 16 %.
- **Tout passe par des ressorts amortis** : le mouvement est continu et organique. Il n'y a ni
  pose tenue, ni claquement en deux images, ni vibration après le choc : le rythme du dessin animé
  manque.
- **Quatre formes**, trois à la fois, et une seule couleur d'émotion (le rouge des cœurs).

## 4. Le principe : tenir et claquer

Le rythme de Tex Avery, c'est une pose **tenue** (rien ne bouge), une anticipation brève, une
explosion en deux images, une vibration, un retour. Sur cet écran, **une pose tenue n'envoie
rien** : elle coûte zéro transfert et zéro dessin. Un visage qui tient puis claque est à la fois
plus drôle et moins cher qu'un visage qui respire sans cesse. C'est ce qui rend la demande
compatible avec sa contrainte.

## 5. Façons de faire

1. **Ajouter des scènes aux tables.** Rapide ; reste sage tant que les amplitudes et le rythme ne
   changent pas, et ne rend rien au processeur.
2. **Un second moteur à images clés** (comme le visage web, ADR-252). Le plus libre à écrire ;
   écarté le 18/12 : deux moteurs à tenir d'accord, en C, sur l'appareil.
3. **Étendre le moteur actuel sur trois axes : le rythme, l'amplitude, les formes, et le rendre
   moins cher d'abord** (retenu). Chaque ajout reste une ligne de table ; le budget de
   conversation baisse avant que le répertoire grandisse.

## 6. Conception proposée

### A. Rendre le visage moins cher, d'abord (aucun changement visible)

Les cibles sont des objectifs, pas des mesures : le lot 1 (le profil) dit lesquelles tiennent.

| Levier | Aujourd'hui (mesuré) | Cible (à confirmer) | Preuve |
|---|---|---|---|
| Faire avancer le modèle | 0,8-0,9 ms par image, endormi compris | ≤ 0,3 ms ; ≤ 0,05 ms quand rien ne bouge | Profil par section sur l'appareil ; films identiques au pixel sur l'hôte |
| Confier à l'écran | ~140 µs par transfert | ≤ 40 µs (une fenêtre par rectangle) | Même image à l'écran ; `handed` au journal |
| Conversation | 30-41 % du cœur 1 | **≤ 15 %** | Plafonds de `test_budget.c` abaissés ; recensement en session |
| Repos éveillé | 20-27 % | ≤ 15 % hors gag | idem |

La cible de conversation vient de l'étude du full duplex : c'est ce qui laisse sa place à
l'annulation d'écho à côté de l'encodeur de la voie LiveKit (46 à 50 % d'un cœur, mesuré le
17/12). Rien de cette partie ne se voit : chaque film reste identique au pixel.

### B. Le vocabulaire d'acteur (arithmétique de pose, comme le 18/12)

- **Tenir** : un pas de scène peut geler la pose (ni respiration ni micro-regard) : zéro envoi.
- **Claquer** : un pas peut demander un ressort raide et sous-amorti : l'arrivée dépasse et revient.
- **La prise (« take »)** : anticipation (l'œil s'écrase), explosion (deux images), vibration,
  retour. La brique de base, en trois tailles (petite en conversation, énorme au repos).
- **Jaillir** : les yeux foncent vers la personne et débordent l'écran, puis reviennent.
- **Télescope** : un œil s'étire vers ce qu'il regarde (un doigt, un bord), l'autre rapetisse.
- **Filer** : un trajet d'un bord à l'autre en trois images, étiré en traînée.
- **Trembler, battre, cogner** : vibration de colère ou de froid, battement de cœur, à l'enveloppe
  réglable.
- **Amplitudes** : hauteur jusqu'à 2 fois le repos, largeur de 0,25 à 1,6, étirement jusqu'à 35 %
  dans une scène ; les grandes tailles sont réservées au repos (elles coûtent en pixels).

### C. Les formes

- **Masques fabriqués à la compilation**, rangés en flash : plus de génération au démarrage
  (424 ms rendus), plus de mémoire vive prise, 9 Ko de flash par forme.
- **Des formes en plus** : étoile, point d'exclamation, point d'interrogation, « Z », veine de
  colère, crâne, éclair, note, ampoule, signe euro. Cinq à l'écran au lieu de trois (pluie de
  larmes, étoiles qui tournent autour de la tête après un choc), au repos seulement.
- **Des pupilles, le temps d'un gag** (décision du propriétaire, § 8) : un disque sombre posé sur
  l'œil, qui permet la pupille en tête d'épingle de la terreur, le regard qui fait le tour de
  l'œil, les spirales de l'hypnose. Le visage ordinaire reste sans pupille : c'est le contraste
  qui fait rire.

### D. La couleur d'émotion (décision du propriétaire, § 8)

Changer l'encre le temps d'une prise ne coûte rien en calcul (c'est une table de couleurs) : rouge
qui monte comme un thermomètre dans la colère, bleu du froid ou de la peur, vert du mal de mer,
rose de l'amour, or de l'éblouissement.

### E. Le répertoire (au repos, tiré par l'humeur, jamais deux fois de suite)

- **Réactions** : la grande prise (pris en main, secoué), les étoiles après une chiquenaude ou une
  chute, la vapeur après trop de tapes (tremblement, rouge, claquement), le mal de mer après trop
  de tours, le loup qui siffle aux retrouvailles (les yeux jaillissent, les cœurs cognent, puis il
  se reprend et fait l'indifférent).
- **Scènes de repos** : le match de tennis (de plus en plus vite, puis le vertige), le périscope
  (un œil qui monte du bas), l'innocent (pris à surveiller, il regarde ailleurs en sifflotant),
  l'ennui qui fait fondre les yeux vers le bas jusqu'à ce qu'on le touche, les moutons comptés.
- **Humour noir et ironie** (bienvenus, décision du 18/12) : le mort qui devient fantôme (les yeux
  montent comme une âme, puis reviennent), la grimace devant la note à la fin d'une session.
- **La batterie et le transport, nouveaux avec l'élément** : l'agonie théâtrale à « Batterie
  faible » (les yeux clignotent comme une ampoule, il « meurt », puis rouvre un œil), le
  soulagement à la charge, le mal de mer d'être porté, le coup d'œil hors de la poche.

### F. En conversation : plus lisible, moins cher

Rien de coûteux n'y joue (règle du 18/12). L'expressivité y vient du rythme : visage d'écoute
**tenu** (parfaitement attentif, zéro envoi) ponctué de battements nets, petites prises sur les
retours de consultation, regard qui claque vers la personne quand LIA lui rend la parole. La voix
anime les yeux par paliers perceptibles au lieu d'un quart de pixel par image.

## 7. Lots

1. **Mesurer** : le profil de `moved` par section, le coût d'un transfert, sur l'appareil ; les
   plafonds de `test_budget.c` relevés comme point de départ.
2. **Moins cher** (partie A) : films identiques au pixel, plafonds abaissés, mesure sur les deux
   cartes.
3. **Le vocabulaire** (partie B) et les formes (partie C), chaque brique avec son test et son
   budget.
4. **Le répertoire** (partie E) et la conversation (partie F).
5. **Jugement du propriétaire au simulateur** à chaque étape (les deux écrans), puis sur la dalle.
6. **Le film de l'accueil** refait (`render-video.ps1`), la documentation, le registre de qualité.

## 8. Les décisions du propriétaire (22/12, 0 h 44 : « ok pour tout »)

1. **Des pupilles le temps d'un gag** : oui. Le visage ordinaire reste sans pupille (registre du
   15/12) ; elles n'apparaissent que dans une scène.
2. **La couleur d'émotion** : oui. Elle s'ajoute aux choix du 18/12 (blanc bleuté, cœurs rouges).
3. **Le visage d'écoute tenu** en conversation (immobile entre deux battements) au lieu de la
   respiration continue : oui.
4. **Le ton** : « l'humour noir sans limite ».
5. **Six gags jetables au simulateur d'abord**, pour régler le ton sur pièces : oui.
6. **L'ordre** : la mesure silencieuse de l'annulation d'écho avant les yeux : oui ; « ok pour
   toutes les mesures nécessaires ».

## 9. Preuves

- Chaque film de conversation tenu sous un plafond abaissé (`test_budget.c`) ; chaque gag sous le
  sien ; aucun pixel hors du disque de la 1.75C (`test_round_screen.c`) ; le rectangle de la 1.8
  inchangé hors des scènes nouvelles.
- Mutants sur chaque lot ; revue à froid ; le simulateur sur les deux écrans.
- Sur l'appareil : le recensement par cœur au repos, endormi, et pendant une session par famille
  de voie (à l'initiative du propriétaire, facturée).

## 10. Taille

Précédent accepté : les yeux vivants du 18/12, une vingtaine de lots sur les mêmes fichiers
(`eyes_core`, `display_out`, leurs tests, le simulateur), faits dans la journée. Ce chantier touche
le même ensemble : du même ordre, en quatre étapes livrables, chacune jugée au simulateur. Le
temps du propriétaire (juger les gags) est à part. Le lot 1 (mesurer) est court et dit si les
cibles du § 6.A tiennent avant d'engager le reste.

## 11. Journal

- 22/12, 0 h 13 – 0 h 40 : préparation (code lu des deux côtés, mesures de la veille relues,
  sources extérieures lues) ; ce dossier et celui de l'étude écrits.
- 22/12, 0 h 44 : décisions du propriétaire (§ 8). Suite : la mesure silencieuse du coût de
  l'annulation d'écho (étude, É0), puis le lot 1.
- 22/12, 1 h 15 : É0 mesuré (dossier de l'étude, § 7). L'interruption à la voix tient avec la
  bibliothèque actuelle (annuleur linéaire, 15 % du cœur 0) sans rien demander aux yeux. La cible
  de conversation (≤ 15 % du cœur 1) reste : pour la marge, et pour le duplex intégral s'il vient.
  Relevé pendant la mesure : assoupi, le dessin prend 10 à 11 % du cœur 1, dont la moitié à faire
  avancer le modèle (0,8 à 0,9 ms par image) : le premier levier du lot 2 est confirmé.
- 22/12, 1 h 15 – 1 h 30 : **lot 1 FAIT, le profil.** Repères de mesure dans le moteur
  (`eyes/eyes_profile.h`, `EYES_PROFILE_SECTIONS`, 0 en usage : rien n'en est compilé) et dans la
  tâche de dessin ; six minutes sur la 1.75C, 33 relevés de 600 images, très stables ; journal
  archivé (`LIA-sauvegardes\companion\bench-fd-aec-2026-12-22\eyes-profile-run1.txt`) ; appareil
  remis sur `8db0575b`. Par image, en microsecondes, à 240 MHz :

  | Étape | Éveillé au repos | Endormi (nuit) |
  |---|---|---|
  | Les ressorts et la chute des billes (`drive`) | 281 | 268 |
  | La composition de la pose (`pose`) | 171 | 169 |
  | Ce qui a changé, ce qui attend (`planning`, `present.h`) | 152 | 108 |
  | Les calques : point, horloge, notice, carte (`layers`) | 113 | 99 |
  | Le metteur en scène (`director`) | 103 | 54 |
  | Ce que disent les autres tâches (`commands`) | 61 | 60 |
  | Le repos de la posture, le souffle, la dérive (`rest`) | 54 | 53 |
  | Le pas des ressorts (`gains` : 24 appels à la bibliothèque mathématique) | 50 | 45 |
  | L'humeur et la mémoire de ce qui se répète (`mood`) | 47 | 45 |
  | Enveloppes sonores, jeu, scène, formes | 32 | 26 |
  | **Total** | **≈ 1 070** | **≈ 935** |

  Constat : **un visage endormi coûte autant qu'un visage éveillé** (6 % du cœur en permanence),
  parce que tout est recalculé à chaque image, que quelque chose ait changé ou non. Les calques et
  les commandes, qui ne changent presque jamais, prennent à eux seuls 160 à 175 µs. La cible de
  0,3 ms du § 6.A est atteignable sans rien changer à l'image : ne recalculer que ce qui a bougé.
- 22/12, 1 h 35 : lu dans le code, la cause la plus lourde sur l'écran rond : les places de chute
  du disque sont **recherchées à chaque image** (trois dichotomies, une centaine de racines
  carrées), code ajouté le 21/12 pour la 1.75C. Plan d'exécution du lot 2 écrit :
  [le moteur moins cher](./2026-12-22-companion-yeux-lot2-moteur-moins-cher.md) (formule à la
  place de la recherche, coefficients gardés, cadence calme, fenêtre par rectangle, six gags).
- 22/12, 1 h 35 – 3 h : **lot 2, premières tâches** (détail et mesures au journal de son plan).
  - Fait et mesuré : le calcul du visage passe de 752 à 583 µs par image éveillé, de 670 à 514
    endormi (18 mutants tués, appareil remis sur `8db0575b`). Ce que « sans changement visible »
    veut dire exactement : les films de l'hôte sont les mêmes au bit près, que les pas soient
    gardés ou recalculés ; sur l'écran rond, les places de chute sont celles de l'ancienne
    recherche au centième de pixel (pas au bit) ; sur l'appareil, le visage avance maintenant par
    pas entiers : même mouvement, lu à des instants réguliers.
  - Constat qui change l'ordre : ce calcul n'est plus le poste principal. Un envoi des deux yeux
    coûte environ 5 ms de processeur, dont les deux tiers pour **le bord doux** (contours, puis
    rampes), et le visage part 27 fois par seconde au repos (mesuré), une cinquantaine quand LIA
    parle (film de l'hôte).
    La cible « ≤ 15 % en conversation » du § 6.A ne se gagnera donc pas par la cadence calme
    (reportée) mais par le bord doux (invisible, à mesurer d'abord), la fenêtre par rectangle
    (à juger sur la dalle) et le visage tenu du § 6.F (visible, déjà décidé).
  - **Six gags d'essai au simulateur, à juger** (décision 5) : la grande prise, le loup aux
    retrouvailles, les étoiles après un choc, le fantôme, l'agonie de la batterie, l'ennui qui
    fond. Ouvrir `devices/companion/tools/sim/out/companion-sim.html`, choisir l'écran, boutons
    « ESSAI · … » sous Réactions. Code d'essai compilé pour le simulateur seul
    (`EYES_TRIAL_GAGS`), à retirer après le jugement.
- 22/12, 12 h 54 – 13 h 43 : **« petit correctif » du propriétaire** (« sauf scène ou tête en
  bas, laisser les yeux bien centrés verticalement. Notamment quand le device est posé à plat et
  que je le prends en main »). L'inclinaison fait rouler les yeux en travers, plus en hauteur ;
  ils ne tombent vers le bord du haut qu'une fois l'appareil franchement tête en bas
  (`EYES_UPSIDE_DOWN_FROM_G`). Tests d'abord (`test_director.c`, `test_acting.c`), 7 mutants tués,
  registre R33. Perdu exprès : sur un plateau tenu à plat, les yeux ne roulent plus vers la
  personne, et une pirouette ne soulève plus la paire.
- 22/12, 14 h 08 – 16 h 20 : **déchirures** (le propriétaire : « quelques petites déchirures
  légères lors de mouvements horizontaux rapides »). Cause lue puis mesurée : la dalle se
  redessine depuis sa mémoire à 59,0 Hz, ligne après ligne, et une image envoyée pendant que ce
  balayage la traverse se voit coupée pendant un rafraîchissement. Le signal de la dalle
  (`LCD_TE`) est câblé sur GPIO 13 des deux cartes. Fait, tests d'abord : `scan_clock` (pur),
  `panel_sync` (interruption), la tâche de dessin calée sur le balayage, `frame_plan_order`.
  Mesuré sur la 1.75C : 18 à 27 % des images envoyées traversées avant, 0 sur 8 178 après, 3 541 à
  3 545 images par minute, aucune en retard (build `aaf8f59a`). Registre R32.
- 22/12, 16 h 55 – 17 h 40 : **relecture à froid** (horloge de balayage, écoute de la ligne,
  tâche de dessin, ordre des rectangles). Quatre corrections, test rouge d'abord à chaque fois :
  - un rebond juste derrière une fin servie en avance faisait lâcher un rythme acquis (neuf
    rafraîchissements d'images envoyées comme avant, le temps de le retrouver) : c'est désormais
    un instant hors du rythme comme un autre ;
  - avec les réglages les plus larges, l'arithmétique sur 32 bits débordait (jamais avec les
    nôtres) : tenue au plus long de 32 rafraîchissements, garde bornée à la hauteur de la dalle,
    le tout tenu par une assertion à la compilation ;
  - le compteur de balayages débordait après quelque 420 jours sans redémarrage : il se compare
    désormais comme un compteur qui reboucle ;
  - la ligne était abandonnée pour de bon quand son magasin de fronts était trouvé plein huit
    prises de suite, ce qu'une tâche de dessin retardée produit aussi avec une dalle qui n'a rien
    fait de mal : `board/sync_watch` (pur, neuf) juge la cadence des fronts, ceux perdus compris.
  - Un mutant a survécu au premier passage (un front « dans le passé » ignoré : la première
    correction rendait l'ancien test muet), un cas ajouté, mutant tué.
  Preuves : `test_scan_clock` 6 903 vérifications, `test_sync_watch` 30, mutants 56 sur 56 et
  8 sur 8, suite de l'hôte complète (69 fichiers) verte, firmware normal construit sans
  avertissement (`27802ea7`, rangé dans `LIA-sauvegardes\companion\bin\27802ea7`).
  Sur l'appareil depuis 17 h 45 (`27802ea7`, remis dès le banc sonore joué) : balayage suivi dès
  le démarrage (16 931 µs), aucune image traversée ni en retard au repos (2 625 envoyées la
  première minute), et pendant les deux sessions vocales du propriétaire qui ont suivi, 0 à 2
  traversées sur 2 700 à 3 100 par minute, 0 ou 1 en retard. La ligne n'a pas été « abandonnée ».
  **Non prouvé** : l'œil du propriétaire ; la 1.8 ; le garde-fou de la ligne face à une vraie
  ligne parasite (prouvé sur l'hôte seulement) ; la fin sans réponse côté porte (il faut un
  réseau qui lâche au bon instant).
- 25/12, 14 h 49 : **le propriétaire** : « je n'ai pas l'impression que les nouvelles scènes ou
  animations se jouent...toujours les mêmes qui reviennent ». Il avait raison, pour deux raisons :
  - les six gags d'essai du 22/12 n'étaient que dans le simulateur, en attente de son jugement ;
    aucun firmware ne les a jamais portés, et cela ne lui a pas été redit à chaque nouveau
    binaire ;
  - sur l'appareil, les onze scènes les plus anciennes prenaient 80 % du tirage, et seules les
    trois dernières jouées étaient écartées : 3,4 scènes par visite étaient des redites.
- 25/12 : **lot 3, écrit pour de bon** (décision : ne plus attendre un jugement au simulateur,
  selon sa consigne « usage direct, analyse après coup » ; `EYES_TRIAL_GAGS` retiré).
  - Le tirage a une mémoire (`EYES_SCENE_HELD_BACK`, `EYES_SCENE_MEMORY`) et des poids refaits,
    réglés au banc sur le tirage seul.
  - Six scènes au repos : le tennis, le périscope, l'air innocent, les moutons, la fonte, le
    fantôme (rare). Quatre réponses : la grande prise (pris en main), le loup (retrouvailles,
    surprise du jour), les étoiles (pichenettes, chute), l'agonie (batterie faible, toujours à
    côté de la notice, jamais à sa place).
  - Façons de faire du § 5 : ressort qui claque, ressort qui coule, pose tenue sans souffle.
  - Le contour a été repris : la pointe d'un œil coupé suit une paupière lente sans saut (139
    niveaux de 255 avant, 62 après), et l'œil ne perd plus un pixel de son bord droit (35 % des
    positions avant, aucune après).
  - Mesuré sur mille visites jouées : 12,8 scènes par visite, 12,3 différentes, 0,5 redite ;
    chaque nouvelle scène une fois en 1,7 à 1,9 visite, le fantôme en 3,8.
  - Chaque gag coûte moins à l'écran qu'un visage qui parle (`test_budget.c`).
  - Preuves : 76 fichiers de tests verts sur 76 (45 039 vérifications), 37 mutants neufs sur 37 tués,
    et les 254 anciens qui touchent le visage rejoués, tous tués ; firmware
    duplex `7a38ff1d` construit sans avertissement, rangé dans
    `LIA-sauvegardes\companion\bin\v020-gags-duplex-7a38ff1d`.
  - Reste du § 6 : pupilles, couleurs d'émotion, vapeur, mal de mer, soulagement à la charge,
    grimace au coût, sortie de poche, petites prises en conversation.
- 25/12, 19 h 07 : **sur la 1.75C**, sur son « oui » (`7a38ff1d` ; retour possible :
  `v020-splash-duplex-59706341`).
  - Lu en trois visites, 67 751 images, aucune en retard. Dans sa main trois minutes, puis posée
    jusqu'au sommeil : 32 réponses (grande prise 4, étoiles 3, fantôme 1) et 18 scènes au repos,
    dont 5 redites. Laissée seule depuis un démarrage, deux fois : 11 et 12 scènes, une redite à
    chaque fois.
  - Vus sur l'appareil : tennis, périscope, moutons, air innocent, grande prise, étoiles, fantôme.
    Pas encore : la fonte, le loup, l'agonie.
  - Cinq redites sur 18, vérifié : le tirage relu dans le binaire est celui des sources, et ses
    gestes rejoués 1 600 fois sur le moteur en donnent 2,8 sur 20 en moyenne (8,9 sur 22 avec
    l'ancien tirage). C'était un mauvais tirage, mais ma demi-redite ne valait que pour une visite
    courte : une visite où l'on joue avec lui montre une vingtaine de scènes, plus que la mémoire.
  - Pour la prochaine version : `EYES_SCENE_MEMORY` à 20 (2,2 redites, aucune condition d'humeur
    perdue). Plus loin, l'humeur ne se verrait plus assez (registre R44).
  - Reste au propriétaire : son avis sur les scènes.
- 25/12, 20 h 00 : **sur la 1.8**, sur son ordre (« mets à jour 1.8 »), après sauvegarde de ses
  réglages et du relevé de plantage, le programme en place vérifié égal au binaire gardé
  (`v020-splash-duplex-59706341`). Même binaire que la 1.75C, réglages et jours ensemble gardés,
  Wi-Fi rejoint au premier essai (-57 dBm), LIA répond à 13 s. Première visite, laissée seule :
  12 scènes, 11 différentes, 14 359 images sans retard, endormie à 258 s.
