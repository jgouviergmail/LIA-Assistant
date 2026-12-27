# Compagnon — une version pour deux cartes : la 1.8 et la 1.75C ronde (21/12/2026)

Chantier ouvert à la demande du propriétaire, le 21/12/2026 : il a reçu une **Waveshare
ESP32-S3-Touch-AMOLED-1.75C** (boîtier aluminium, écran rond 466 × 466) et demande si le firmware du
compagnon, écrit pour la **ESP32-S3-Touch-AMOLED-1.8**, lui convient ; sinon, « une seule version qui
s'adapte selon le device et sans impact sur les performances ». Feu vert : « oui go » (18 h 35).

Suite de [l'énergie et la mémoire](./2026-12-19-companion-energie-memoire.md). Architecture :
[COMPANION_FIRMWARE.md](../../technical/COMPANION_FIRMWARE.md). Risques :
[COMPANION_QUALITY.md](../../technical/COMPANION_QUALITY.md).

## Décisions du propriétaire

- Une seule version : la carte est reconnue au démarrage, le reste suit.
- Les yeux gardent **la même taille en pixels** que sur la 1.8. Il les a vus tourner sur l'écran rond
  (banc, moteur réel) : « ça va c'est propre ».
- Wi-Fi dans le boîtier : « on verra plus tard pour le wifi si c'est un problème ». Pas de lot.
- Soir du 21/12 (lot 6) : le double toucher ferme l'écoute comme il l'ouvre ; PWR ferme la carte
  d'état ; PWR maintenu éteint, et rallume, « en prévision de la batterie » (sur USB, on
  débranche) ; le niveau du micro sur la carte d'état, à côté du volume ; une batterie
  « lithium polymère 702530 450 mAh 3,7 V » pour la 1.75C ; « gestion de l'alimentation et
  consommation optimales et minimales sans pour autant dégrader le fonctionnel ».
- La même clé dans les deux binaires (le même fichier de réglages) : normal, pas de clé par carte.
- Le full duplex : plus tard, par carte, d'abord la 1.75C (ES7210, deux micros, la sortie de
  l'ES8311 rebouclée sur MIC3 comme référence d'écho) ; la 1.8 reste en half duplex.

## Ce que le banc a mesuré (21/12, carte du propriétaire, journaux archivés)

Banc hors dépôt, une étape par appui puis minuté ; source et journaux :
`%USERPROFILE%\LIA-sauvegardes\companion\bench-175c-2026-12-21\`. Flash d'usine sauvegardée avant
toute écriture (16 premiers Mo, toute la table d'usine) : `factory-1.75c-2026-12-21.bin`.

| Point | 1.8 V2 (avant) | 1.75C (mesuré) |
|---|---|---|
| Signature I2C | TCA9554 0x20, CST820 0x15, PCF85063 0x51 | ni 0x20 ni 0x51 ; ES7210 0x40, CST9217 0x5A |
| Écran | 368 × 448, CLK GPIO 11, reset et alimentation par l'expandeur, décalage X 16 | rond 466 × 466, CLK GPIO 38, reset GPIO 1, TE GPIO 13 (59 Hz), décalage X 6, init Waveshare (page 0x20 : 0x19 = 0x10, 0x1C = 0xA0) |
| Tactile | registre 0x02, 5 octets, INT GPIO 21 | registre 16 bits 0xD000, 10 octets, octet 6 = 0xAB sinon aucun rapport (repos), INT GPIO 11, reset GPIO 2 ; axes en miroir (vu : le point suit le doigt) ; un rapport toutes les 30 ms environ |
| IMU (QMI8658 0x6B) | droite = +y, bas = −x, avant = −z | droite = −y, bas = −x, avant = +z (vu : le point tombe vers le sol) ; gyroscope z positif en sens antihoraire |
| PWR | ligne 4 de l'expandeur, haut appuyé | GPIO 3 (BSS138), haut appuyé ; l'AXP2101 coupe la carte à 4 s d'appui (son défaut ; 6 s une fois réglé, lot 6) |
| Micro | ES8311, une entrée | ES7210 MIC1 + MIC2, l'ES8311 en sortie seule ; à 24 dB une voix à 30 cm arrive à −40 / −53 dBFS |
| Horloge | PCF85063 | aucune (déjà géré : l'heure vient du serveur) |
| Flash | 16 Mo | 32 Mo (le schéma en annonce 16) : la table de 16 Mo convient |

## Conception

1. **Reconnaître avant de piloter.** Seul le bus I2C (mêmes broches) sert avant la décision :
   TCA9554 à 0x20 = famille 1.8 (puis V1 ou V2 par le tactile, comme avant) ; ni 0x20 mais ES7210 à
   0x40 ou CST9217 à 0x5A = 1.75C ; sinon carte inconnue, aucune broche propre à une carte n'est
   pilotée (pas d'écran, pas de son). La décision est une fonction pure, testée sur l'hôte.
2. **Un profil par carte**, une table constante (`components/board/boards/`) : broches de l'écran et
   son initialisation, tactile, bouton PWR, codecs, axes du capteur, forme et pas de l'écran. Le
   code commun lit le profil une fois au démarrage : les chemins chauds (dessin, son, capteurs)
   sont ceux d'aujourd'hui.
3. **La forme de l'écran** (rectangle ou disque) est un fait de la carte, publié par
   `board_display_round()`, et dit au moteur et aux calques par leur configuration :
   - la scène garde la paire d'yeux dans le disque (translation vers le centre, aucune paroi ne la
     déplace en une image : la sortie d'une scène ouvre le disque comme elle ouvre les bords) ;
   - la chute vers un bord tombe sur l'arc, pas sur un coin invisible ;
   - le point d'écoute passe en haut au centre (le coin n'existe pas), l'horloge le suit, la scène
     « regarder sa lumière » regarde là ;
   - la notice tient dans la corde du disque ;
   - la carte d'état tient déjà dans le disque (vérifié par un test).
   Sur la 1.8, chaque valeur reste celle d'aujourd'hui : les tests existants (films et budgets)
   en sont la preuve.
4. **Rien en plus en mémoire interne** : les bandes de dessin se comptent en pixels (5 888, soit
   16 lignes de la 1.8) et non en lignes ; un écran plus large prend des bandes moins hautes.
5. **Les gestes en grandeurs physiques** : les seuils (en pixels de la 1.8) sont mis à l'échelle
   par le rapport des pas (0,0789 mm contre 0,0954 mm nominaux, soit 0,827) ; facteur 1 exact
   sur la 1.8.
6. **Le son** : l'enregistrement passe par l'ES7210 sur la 1.75C, au même format (deux voies,
   « MN ») ; le gain du micro est propre à chaque carte (1.75C : 12 dB, provisoire, pour arriver au
   niveau de travail de la 1.8) ; la plage de volume reste commune, à juger à l'oreille.

## Lots

1. **Couche carte** : fonctions pures (reconnaissance, rapports tactiles, axes) en TDD ; profils ;
   pilotes communs dans `port/` ; son par profil ; firmware construit sans avertissement.
2. **Écran rond** : moteur (disque, chute, ligne des yeux, scène de la lumière), calques (point,
   notice), gestes ; tests de l'écran rond (aucun pixel allumé hors du disque) ; branchement.
3. **Simulateur** : choix de l'écran (1.8 ou 1.75C ronde) pour juger avant tout flash.
4. **Documentation** : guide, architecture, qualité, README.
5. **Preuves sur les cartes** : le même binaire sur la 1.75C puis sur la 1.8 (journal de
   démarrage, visage, tactile, PWR, capteur) ; une courte session facturée par carte, à
   l'initiative du propriétaire.
6. **Boutons, batterie, carte** (demandes du soir) : le double toucher qui ferme, PWR qui ferme la
   carte, l'AXP2101 réglé pour la batterie, l'extinction et l'allumage par PWR, la barre du micro ;
   textes publics (chapitre 13 de `/presentation`, FAQ, cartes vivantes) et documentation.

## Journal

- 21/12, 17 h 00 – 18 h 30 : analyse de compatibilité (BSP 3.0.1, schéma, pilote CST9217, exemples)
  ; sauvegarde d'usine ; banc en quatre versions (la troisième, minutée, a enfin donné toutes les
  mesures) ; décisions ci-dessus.
- 21/12, 18 h 35 : feu vert, début du lot 1.
- 21/12, lot 1 FAIT : `components/board` refait (`src/` pur : `board_models.c`, `touch_report.c` ;
  `boards/` : un profil par carte ; `port/` : les pilotes communs, `touch.c` des deux familles,
  `audio.c` ES8311 seul ou ES8311 + ES7210) ; `board_pins.h` dissous ; `DISPLAY_BAND_PIXELS`
  remplace `DISPLAY_BAND_LINES` (368 × 16 : la même mémoire interne sur les deux cartes) ;
  `EYES_CENTER_ABOVE_MIDDLE_PX` (212 sur la 1.8, inchangé) ; tests `test_board_models` et
  `test_touch_report` écrits rouges puis verts ; firmware sans avertissement. Flashé sur la 1.75C
  (COM9) : reconnue, visage, tactile, capteur, son, Wi-Fi à -84 dBm, LIA ; une session ouverte par
  le propriétaire.
- 21/12, lot 2 FAIT : la paire gardée dans le disque (`keep_pair_in_disc`, le moindre retour vers
  le centre), les chutes calculées sur le disque (`eyes_stage_round_rooms`), la variante haute de
  `EYES_SCENE_CHECK_LIGHT`, le point en haut au centre, la notice à la corde du disque
  (`DISPLAY_NOTICE_ROUND_*`), les gestes à l'échelle (`gesture_config_scale`) ; une seule porte
  pour la forme de l'écran (`display_out/src/screen_layout.c`), lue par l'appareil, le simulateur
  et les tests ; `test_round_screen` (aucun pixel hors du disque sur tous les films, scènes,
  orientations, doigts ; la place de la chute sur l'arc au plancher ; toutes les notices entières
  en six langues).
- 21/12, lot 3 FAIT : le simulateur choisit l'écran (`sim_board`, les faits des cartes, la même
  porte de mise en page) ; vu au navigateur : disque, point en haut, notice, chute sur l'arc à 90°.
- 21/12, revue à froid des lots 1 à 3, quatre défauts corrigés, chacun prouvé : le statut
  rapportait l'identifiant interne de la variante de scène (le script garde désormais la scène
  demandée, `played` celle dont il joue les pas) ; `touch_failed` comptait les « pas de rapport »
  de la CST9217 ; les sondes T9 de la 1.8 auraient écrit les registres de l'ES8311 dans l'ES7210
  (`trial_board.h` : elles refusent une autre carte) ; « rien que le bus sur une carte inconnue »
  corrigé (le rail audio d'un AXP2101 identifié est réglé, comme sur les deux cartes). Mutants :
  20 sur 20 tués après deux tests ajoutés (le moindre retour sur l'arc ; la place de la chute au
  plancher : sans eux, le retour au centre et les débattements du rectangle survivaient).
- 21/12, lot 4 FAIT : guide (§ 2 les deux cartes, le piège du Wi-Fi, l'écran noir), architecture
  (« The boards », la forme de l'écran, la scène, les gestes, l'heure), qualité (R28, la règle
  apprise, R26/R27 remis dans l'ordre), README ; `task lint:docs:preview` vert.
- 21/12, soir : build final `a243e560` flashé sur la 1.75C, ELF archivé
  (`LIA-sauvegardes\companion\elf\lia_companion-2026-12-21-a243e560-175c-round.elf`) ; démarrage
  propre, Wi-Fi à -88 dBm.
- 21/12, nuit, lot 6 FAIT (boutons, batterie, carte) :
  - le double toucher est un appui de BOOT dans toutes les phases (`listen_step`) ;
  - PWR, carte affichée : `layer_card_close` (elle part aussitôt, un doigt ne la retient plus ; en
    venue, elle ne vient pas) ;
  - l'AXP2101 réglé au démarrage, pareil sur les deux cartes (`src/axp2101.c` pur,
    `port/pmu_axp2101.c`) : les rails non câblés coupés (DCDC1 et ALDO1 seuls, d'après les deux
    schémas) ; la charge à la moitié de `COMPANION_BATTERY_MAH` (200 mA pour 450 mAh), à 4,2 V,
    arrêtée à 25 mA, précharge à 50 mA ; le profil JEITA écrit (son défaut vient de l'eFuse de
    chaque puce) quand la thermistance répond, relu dans le journal ; la touche : allumage à 1 s,
    coupure matérielle à 6 s ; VOFF à 3,0 V ; la batterie coupée de la carte à l'arrêt (< 40 µA) ;
    la broche de la LED de charge (un point de test) coupée ;
  - la batterie surveillée (`sys/battery_watch`, pur) : « Batterie faible » une fois à 15 %
    (réarmée au-dessus de 20 % ou sur USB), extinction propre à 3,35 V tenus trois lectures
    (toutes les 10 s), jamais sur USB ;
  - l'extinction propre (`power_off_cleanly`) : la session finie chez LIA (4 s au plus), les faits
    du lien écrits, le fondu, puis le relâchement de PWR attendu (8 s au plus : la fiche ne dit pas
    si un appui en cours rallumerait), puis la coupure (2 s pour qu'elle vienne, sinon un
    redémarrage propre) ;
  - le micro : `board/mic_level.c` pur, le niveau 0-100 autour du gain calibré (50), 0,3 dB par
    point, au pas de 3 dB, appliqué tout de suite sur les deux cartes (la 1.8 le réécrit à chaque
    ouverture) ; la seconde barre de la carte (`layer_card` à deux barres : la plus proche du
    doigt bouge) ;
  - textes : `power_charging`, `power_charged`, `battery_low`, `powering_off`, `card_mic` en six
    langues ; `restarting` retiré.
- Erreur de ma part, corrigée : la 1.8 porte bien une thermistance de 10 kΩ sur TS (RP2 au
  schéma), comme la 1.75C (RP4) ; le commentaire de l'exemple Waveshare (« disable TS ») contredit
  son propre schéma, et le propriétaire avait raison. D'où la détection à l'exécution
  (`meet_the_sensor`), une seule configuration pour les deux.
- Vérifié au schéma de la 1.8 (bloc KEYS) : PWR (Key3) tire PWRON à la masse par RP7, recopié par
  un BSS138 vers EXIO4 : l'allumage par PWR vaut pour les deux cartes.
- Fiche de l'AXP2101 contradictoire sur la limite haute de charge (p. 22 : vers 45 °C ; p. 37,
  REG55H : vers 55 °C, défaut 58h) : tranché par le profil JEITA (4,1 V au-dessus de 45 °C, plus de
  charge au-dessus de 55 °C, demi-courant sous 10 °C, rien sous 0 °C).
- Revue à froid : cinq défauts corrigés. Une valeur de barre perdue quand PWR ferme la carte sous
  un doigt (test rouge puis vert) ; `closing` survivant à un nouvel affichage (idem) ;
  « restarting instead » écrit alors que la coupure réussissait (la coupure est attendue) ;
  l'horodatage de « power manager » avant ses propres lignes ; et, vu au simulateur sur l'écran
  rond, des étiquettes coupées (« Dernière ses… », « Stromversor… », « Ultima sessi… ») : la seconde
  barre remontait les lignes vers le haut étroit du disque, et toutes étaient coupées à la corde
  du haut. Chaque ligne est désormais rangée dans sa propre corde (la séparation des colonnes se
  décale si une étiquette le demande, une valeur trop longue se coupe dans sa ligne), le rectangle
  inchangé ; test rouge (six coupes) puis vert, dans les six langues, avec un SSID de 32 octets.
  Deux risques fermés : la coupure pendant que PWR est encore tenu, JEITA laissé à l'eFuse.
- Mutants : 24 sur 24 tués (dont trois grâce à des tests renforcés : un niveau hors plage, un doigt
  sur une carte fermée, un SSID de 32 octets qui pousse la séparation des colonnes).
- Textes publics : chapitre 13 (`landing.chapters.c12.how`, `b1_d`), fiches `companion_device` et
  `companion_conversation`, FAQ q8 et `docs/knowledge/51_external_access.md`, en six langues ;
  cartes vivantes (briques `t.companion` et `f.companion` en six langues, re-tamponnées ; LIA
  désignée au féminin dans trois langues, remplacé) ; README (la puce du médaillon). Documentation :
  guide (cartes, réglages, ports, carte d'état, « Power », notices, dépannage), architecture
  (§ 2, § 8, § 10, § 11), qualité (R21, R24, R29), README du dossier. `task lint:i18n` et
  `task lint:docs:preview` verts.
- Builds : `3de1c584`, `061b907e`, `71768bbd` et `fc869c36` flashés en cours de lot ; build final
  **`8db0575b`** (la carte rangée ligne par ligne) sur la 1.75C, ELF archivé
  (`LIA-sauvegardes\companion\elf\lia_companion-2026-12-21-8db0575b-power-final.elf`) ; suite d'hôte
  verte (62 fichiers), firmware sans avertissement. Démarrage : `pmu: sensor on TS: 358 mV, 34.2 C:
  it guards the charge (JEITA on)`, rails 0x01/0x01, charge 200 mA, `power manager: ESP_OK`, visage
  à 60 images/s (`late=0`). Piège vu : la première capture après le flash avait perdu ces trois
  lignes (la liaison USB au redémarrage) ; la seconde les montre : relire avant de conclure.

## Reprendre

1. Lire la dernière entrée du Journal.
2. `pwsh devices/companion/tools/host-test.ps1` vert avant toute reprise.
3. Jamais la version 1.8 d'avant ce chantier sur la 1.75C (GPIO 11 : sortie du tactile).
4. Reste du lot 5 : la 1.8 (COM8, à brancher par le propriétaire). D'abord sauvegarder son flash
   (`8db2ad00`), puis `8db0575b` : démarrage (`model=1.8 v2`), `pmu: sensor on TS`
   (RP2) et `JEITA on`, les rails réduits à DCDC1 et ALDO1 (l'écran, le tactile, l'horloge et le
   son doivent répondre), le visage, PWR, le capteur ; puis une courte session facturée par
   carte, à l'initiative du propriétaire (le son de la 1.75C dans les deux sens : R28).
5. Avec les éléments (R29) : la charge (« en charge N % »), débranché (« batterie N % »), PWR
   maintenu qui éteint puis 1 s qui rallume, « Batterie faible », l'extinction à la fin et le
   rebranchement qui rallume et recharge ; l'autonomie au repos et en conversation.
6. Lot C, après ces mesures : la veille légère automatique au repos, le capteur au repos, la
   cadence au repos ; rien de visible sans le jugement du propriétaire.
7. Le full duplex : un chantier à part, la 1.75C d'abord. Préparé le 22/12 :
   [l'étude](./2026-12-22-companion-full-duplex-175c-etude.md) (verrou des dépendances, précédent
   xiaozhi, étapes à verdict mesuré) et, lié par le budget du processeur,
   [les yeux « Tex Avery » sous budget](./2026-12-22-companion-yeux-tex-avery-plan.md). Les deux
   attendent les décisions du propriétaire ; rien n'est codé.
8. Les fichiers neufs à indexer (`git status` : `??` sous `devices/companion` et ce plan), les
   anciens de `boards/waveshare_s3_amoled_1_8/` supprimés.
