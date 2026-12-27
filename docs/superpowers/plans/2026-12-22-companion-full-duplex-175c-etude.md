# Compagnon — le full duplex sur la 1.75C : étude (22/12/2026)

**Statut : APPROUVÉE le 22/12 à 0 h 44 (« ok pour tout », « ok pour toutes les mesures
nécessaires »). Les décisions du § 9 sont prises ; les mesures suivent le Journal (§ 11). É0, É1
et É1b sont faits (É1b : la voix du propriétaire à travers l'annuleur, 22/12 à 17 h 40, § 7). Le
verdict n'est PAS rendu : il se joue sur une vraie session en duplex intégral (É2 redéfinie,
§ 7), que le propriétaire a demandée le 22/12 à 18 h 07 (« le vrai full duplex est la vraie
solution ») avec son ordre pour faire de la place (18 h 22 : les yeux à 30 images par seconde,
puis l'encodeur, puis éventuellement la bibliothèque récente) et son critère (« il faut garder de
la marge »). État au 22/12, 19 h 50 : l'encodeur coûte trois fois moins (fait, en usage), le
réglage 1 de l'essai déborde (joué, puis mesuré au banc É4), le réglage 2 (annuleur seul) est sur
l'appareil et attend sa session (Journal, § 11). Une première lecture négative, donnée le 22/12 à
15 h 37, a été retirée à 15 h 50 après la réaction du propriétaire et la relecture des sources
(§ 12). État au 23/12, 3 h 10 : les essais par la couche tout-en-un d'Espressif gardaient 31 Ko
de mémoire à chaque session (ma faute) ; la chaîne du micro est récrite dans le dépôt, ses
étages appelés un par un, l'annuleur seulement sous la voix de LIA. **Les sessions sourdes
avaient une autre cause, trouvée le 23/12 à 2 h 30** : le port audio partagé perdait son
horloge à partir de la troisième session après un démarrage (les comptes qu'en tient la
bibliothèque du codec), sur le firmware normal comme sur le duplex ; corrigé, reproduit puis
prouvé au banc. Le propriétaire a joué trois sessions de suite sur le duplex corrigé à 3 h :
« testé, a priori c'est ok ». L'appareil porte ce firmware (`final4-duplex-465ffd28`). « Déjà
en conversation » reste côté serveur tant que LIA n'est pas déployé (sa décision : pas de mise
en production pour l'instant) ; l'appareil redemande seul la porte et attend la réponse d'une
ouverture 16 s au lieu de 10.**

Demande du propriétaire (22/12, 0 h 13) : « étudier la possibilité de faire du full duplex sur
1.75C grâce à ses équipements spécifiques », un seul programme pour les deux cartes. Sujet lié :
[les yeux sous budget](./2026-12-22-companion-yeux-tex-avery-plan.md).

Ce que le full duplex doit apporter, dans ses mots du 16/12 : « l'avantage du live audio est de
pouvoir interrompre pendant la prise de parole, dans les deux sens ». Aujourd'hui l'appareil est en
alternat (décision du 17/12) : le micro se ferme quand LIA parle, et un doigt sur les yeux la coupe.

## 1. Pourquoi cela avait échoué (mesuré sur la 1.8, 16-17/12)

Journal : [plan du firmware](./2026-12-15-companion-firmware-plan.md), T9 et T10.

- L'écho se laissait annuler : en mode « communication » économique avec réduction de bruit, écho
  résiduel à −96 dBFS et la personne par-dessus à −72 (24 dB d'écart) ; aucune parole détectée sur
  l'écho seul. **L'interruption à la voix était faisable côté signal.**
- C'est le calcul qui a lâché, et sur une seule voie, celle de LiveKit (agents Fish Audio) :
  l'annulation d'écho « communication » (27 à 32 % d'un cœur), l'encodeur Opus (46 à 50 %, mesuré)
  et les yeux se sont retrouvés sur le même cœur : micro en retard 71 % du temps, puis chien de
  garde.
- Limite propre à la 1.8 : l'entrée analogique de son micro sature dès le volume 50-60 au gain du
  pilote, et reste propre jusqu'à 80 une fois le préamplificateur baissé à 15 dB.

Depuis : les voies WebSocket (ElevenLabs, Gemini Live, Fish Realtime) n'encodent rien en Opus, le
micro y est simplement pompé (12 % du cœur 1), et la charge par tâche et par cœur se lit au journal.

## 2. Ce que la 1.75C apporte vraiment (schéma, exemple Waveshare, xiaozhi)

- **Un convertisseur à part pour l'écoute** (ES7210) : deux micros (MIC1, MIC2), gain réglable de
  0 à 37,5 dB : la marge qui manquait à la 1.8.
- **Une référence d'écho câblée** (d'après le schéma) : la sortie de l'ES8311 vers le haut-parleur
  revient sur MIC3. L'annuleur compare le micro à ce que le haut-parleur joue vraiment, volume
  compris ; sur la 1.8 la référence était la copie numérique d'avant le volume.
- **Pas de puissance de calcul en plus** : même processeur, même mémoire. L'avantage est dans le
  son, pas dans le calcul.
- **Aujourd'hui cette référence n'est pas lue** : nous enregistrons MIC1 et MIC2 en I2S standard à
  deux voies (`board/port/audio.c`). La lire demande la réception en TDM à quatre voies ; l'ordre
  des voies est MIC1, MIC3, MIC2, MIC4 (lu chez xiaozhi, cohérent avec le « RMNM » de l'exemple
  Waveshare et avec le schéma).

**Un précédent sur cette carte précise** : le projet xiaozhi-esp32 (branche principale, lue le
22/12) propose l'annulation d'écho sur l'appareil pour la `esp32-s3-touch-amoled-1.75`, variante
1.75C comprise : émission en I2S standard, réception TDM à 4 voies, un micro et la référence,
mode « full duplex » économique, suppression non linéaire au plus fort, sans réduction de bruit.
C'est chez eux une option, désactivée par défaut, qui demande « un chemin de référence propre ».
L'exemple d'assistant de Waveshare pour cette carte lit lui aussi la référence (« RMNM ») et
annule l'écho en mode reconnaissance.

## 3. Ce que sait faire la bibliothèque (chiffres d'Espressif, ESP32-S3 à 240 MHz, un micro)

| Mode | Coût d'un cœur | Mémoire interne | Disponible chez nous |
|---|---|---|---|
| Reconnaissance, économique (linéaire) | 7,2 % | 18,8 Ko | **oui** (esp-sr 2.1.5) |
| Reconnaissance, haute performance | 14,1 % | 8,2 Ko | oui |
| Communication, économique | 27,3 % | 26,9 Ko | oui (mesuré le 16/12 : −96 dBFS) |
| **Full duplex, économique** | **19,6 à 20,3 %** | 12,4 à 30,9 Ko | **non** : esp-sr 2.4.3 au moins |
| Full duplex, haute performance | 25,3 % | 20,3 Ko | non |
| Full duplex à deux micros | 40,3 % | 12,4 Ko | non |
| Réseau de neurones (AECNET1) | 53,7 % | 14,2 Ko | non (3.0 bêta) |

Ces chiffres sont ceux de la documentation d'Espressif (bruit plein niveau, filtre de longueur
4), pas des mesures sur notre carte, sauf la ligne « communication » (T9).

## 4. Le verrou : les dépendances (lu au registre d'Espressif, 22/12)

- Le SDK LiveKit, dans toutes ses versions jusqu'à la dernière (0.3.13 du 16/12), exige
  `esp_capture` 0.7.x.
- `esp_capture` 0.7.x fige esp-sr en **2.1.5 exactement**.
- Le mode « full duplex » est arrivé en esp-sr 2.4.3 ; `esp_capture` ne l'accepte qu'à partir de sa
  0.8.2, et ses versions 1.x exigent en plus le pilote des convertisseurs en 2.0 bêta.

Tant que la voie LiveKit est dans le firmware, le mode « full duplex » d'Espressif **ne se lie
pas**. Trois issues : attendre un SDK LiveKit sur `esp_capture` récent ; embarquer une copie
locale d'`esp_capture` au verrou assoupli (une dette à entretenir) ; ou faire sans, avec les modes
de la 2.1.5.

## 5. Le budget du processeur (déduit des mesures, à vérifier au banc)

| Moment | Cœur 0 | Cœur 1 |
|---|---|---|
| Repos (mesuré, 1.75C) | 4 % | 27 % (les yeux) |
| Voie WebSocket, LIA parle | réseau, lecture | yeux 30-41 %, pompe du micro 12 % |
| Voie LiveKit, LIA parle (banc du 17/12) | 33-35 % | 32-33 % |
| Voie LiveKit, la personne parle (banc, majorant) | 37 % | **87-90 %** (Opus et les yeux) |

Le banc du 17/12 tournait avec les yeux d'avant le 18/12, plus légers (9 à 10 % du cœur 1) : avec
ceux d'aujourd'hui (25 à 35 % mesurés dans la session du 18/12), le cœur 1 est plus chargé encore
quand la personne parle sur la voie LiveKit.

L'annuleur (7 à 27 % selon le mode) tient à côté de « LIA parle » sur les deux voies. Le point
serré est la voie LiveKit quand la personne parle : c'est là que les yeux doivent rendre de la
place (cible : 15 % du cœur 1 en conversation, dossier des yeux). La mémoire interne est l'autre
budget : 19 à 27 Ko de plus, quand une session LiveKit descend déjà à 42 Ko libres.

## 6. Trois façons d'y arriver

1. **Le duplex intégral** : l'annuleur tourne en permanence, le micro part sans cesse, le
   fournisseur décide qui parle. C'est le « vrai » full duplex. Il exige que l'écho résiduel soit
   assez bas pour que LIA ne se coupe pas elle-même : c'est le rôle du mode « full duplex »
   d'Espressif (verrou du § 4), ou du mode « communication » de la 2.1.5 (27 %).
2. **L'interruption à la voix** (recommandée d'abord) : l'alternat reste, mais pendant que LIA
   parle l'annuleur nettoie le micro et un détecteur local guette la personne. Dès qu'elle parle
   par-dessus : la voix de LIA est coupée sur place (comme le fait le doigt aujourd'hui), le micro
   s'ouvre, et les 300 dernières millisecondes nettoyées partent d'abord, pour ne pas perdre le
   début de la phrase. Le fournisseur n'entend jamais l'écho. L'annuleur ne tourne que quand le
   haut-parleur joue : il ne rencontre jamais l'encodeur Opus à pleine charge. Possible avec la
   bibliothèque actuelle, sur les deux voies.
3. **Rester en alternat** : le doigt coupe. Zéro risque, zéro gain.

La 2 donne ce que la demande du 16/12 voulait (couper LIA à la voix) sans dépendre du verrou. La 1
reste ouverte ensuite, si le banc montre que le mode « full duplex » d'Espressif vaut la migration.

## 7. L'étude, par étapes courtes à verdict mesuré

**É0 — Le coût, en silence (aucun son, aucune session, à toute heure).** Sur la 1.75C :
`aec_process` chronométré pour chaque mode de la 2.1.5 (sonde dans le firmware, sur le modèle du
banc de charge du 17/12), et le mode « full duplex » de la 2.6 dans un banc à part, hors du dépôt
(sur le modèle du banc du 21/12), donc sans toucher aux dépendances du firmware. Verdict : le coût
réel de chaque mode sur notre carte, mémoire comprise.

**É1 — L'écho, avec du son (le propriétaire présent, une dizaine de minutes de sa voix).** La
réception TDM à quatre voies à côté de l'émission, comme chez xiaozhi ; quelle voie porte quoi ; le
niveau de la référence ; le couplage micro/haut-parleur dans le boîtier aluminium, volume par
volume ; où l'entrée sature ; puis, pour chaque mode : l'écho résiduel, la personne par-dessus,
les fausses détections sur l'écho seul. Les sondes du 16/12 (`livekit_trial/aec_probe.c`,
`audio_probe.c`) sont à porter sur l'ES7210 : elles refusent aujourd'hui toute autre carte que la
1.8.

**É2 — Verdict.** Passe si : la personne reste au moins 15 dB au-dessus de l'écho résiduel au
volume d'usage, aucune fausse détection sur l'écho seul en deux minutes, le mode retenu tient son
coût à côté de « LIA parle » sans image en retard ni micro en retard, et la mémoire interne reste
au-dessus du plancher de l'entretien. Sinon : on reste en alternat, chiffres à l'appui.

**É3 — L'intégration (seulement après un verdict positif, et un plan à part).** Une capacité de
carte dans le profil (« référence d'écho »), activée sur la 1.75C seule ; la 1.8 garde l'alternat.
La réception TDM, la disposition micro + référence, l'annuleur, le détecteur (fonction pure,
tests d'hôte), la porte des tours qui l'écoute ; une session de validation par voie, à l'initiative
du propriétaire.

### Résultats d'É0 (22/12, 1 h – 1 h 45, sur la 1.75C, en silence)

**La bibliothèque du firmware (esp-sr 2.1.5)**, sonde dans le firmware
(`livekit_trial/src/aec_cost_probe.c`, interrupteur `APP_E0_AEC_COST_PROBE`), le visage en marche,
12 s par mode sur chaque cœur, écho synthétique au rythme réel ; part lue au recensement par cœur :

| Mode | Part d'un cœur | Mémoire interne tenue | PSRAM |
|---|---|---|---|
| Reconnaissance, économique | ≈ 15 % (4,7 ms par trame de 32 ms) | 0,2 Ko | 98 Ko |
| Reconnaissance, haute performance | 15,4 % (cœur 0), 14,9 % (cœur 1) | 0,3 Ko | 106 Ko |
| Communication, économique | 33,5 % (cœur 1), 35,5 % (cœur 0, temps écoulé) | 20,7 Ko | 76 Ko |
| Communication, haute performance | 38,8 % (cœur 0), 38,1 % (cœur 1) | **64,0 Ko** | 79 Ko |

Aucune trame en retard, aucune image en retard du visage, y compris sur le cœur du dessin sous
lui. Mais pendant les modes « communication » la mémoire interne libre est tombée à 21,9 Ko, **au
plus bas 7,8 Ko**, sans aucune session : ces modes sont exclus par la mémoire, avant même leur
coût. Les modes « reconnaissance » ne prennent presque rien en interne.

**La bibliothèque récente (esp-sr 2.6.2)**, banc à part hors du dépôt
(`%USERPROFILE%\LIA-sauvegardes\companion\bench-fd-aec-2026-12-22\`), mêmes réglages de processeur,
de PSRAM et de caches que le firmware, rien d'autre ne tournant, 9 s par cas. Les deux dernières
colonnes viennent d'un écho **synthétique** (un bruit, sa copie retardée de 5 ms à mi-niveau, puis
une « voix » de bruit 15 dB plus faible par-dessus) : une borne haute, pas une pièce réelle.

| Cas | Part d'un cœur | Mémoire interne | Écho −16,8 dBFS, il reste | La voix proche (−31,8 dBFS) ressort à |
|---|---|---|---|---|
| Reconnaissance, économique (linéaire) | 6,9 % | 12,6 Ko | −52,9 dBFS | −34,1 (préservée) |
| Reconnaissance, haute performance | 15,4 % | 8,5 Ko | −58,2 | −34,1 |
| Communication, économique | 30,2 % | 19,7 Ko | −86,4 | **−64,0** (écrasée) |
| Full duplex, économique | 20,1 % | 12,7 Ko | −87,1 | **−61,6** |
| Full duplex, haute performance | 27,2 % | 8,5 Ko | −96,0 | −64,1 |
| Full duplex éco, suppression « normale » | 20,1 % | 12,7 Ko | −82,9 | −52,6 |
| Full duplex éco, « très agressive » | 20,1 % | 12,7 Ko | −87,2 | −64,5 |
| Full duplex éco, partie linéaire seule | 6,9 % | 12,7 Ko | −52,9 | −34,1 |

**Ce que cela dit :**

1. Les chiffres d'Espressif se retrouvent sur notre carte avec leur version (6,9 %, 20,1 %,
   27,2 %). Avec la nôtre, le mode « reconnaissance économique » coûte le double (15 %) : il a été
   allégé depuis.
2. **Les modes à suppression non linéaire (« communication », « full duplex ») étouffent une voix
   plus faible que l'écho** : ici une voix 15 dB sous l'écho ressort 20 à 30 dB plus bas encore.
   Le duplex intégral ne vaudra donc que ce que vaut le rapport entre la personne et l'écho **au
   micro** : c'est É1 qui le dira (volume, boîtier, distance).
3. **Le mode linéaire laisse la voix intacte** et retire 36 à 41 dB d'un écho linéaire : la
   personne ressort 19 dB au-dessus de ce qui reste. C'est ce qu'il faut à un détecteur local.
4. Le réglage de la mémoire (« en PSRAM ») ne déplace pas les 12,7 Ko internes du mode « full
   duplex ».
5. La version 2.6 tire une bibliothèque de plus (esp-dl) : la migration pèserait aussi en flash.

**Verdict d'É0.** L'interruption à la voix (façon 2) tient **avec la bibliothèque actuelle** :
annuleur linéaire, 15 % du cœur 0 pendant que LIA parle (33 à 35 % occupés sur la voie LiveKit,
mesure du 17/12, soit la moitié du cœur), sans mémoire interne en plus. Les yeux n'ont rien à
rendre pour cela ; leur cible reste utile pour la marge et pour le duplex intégral. Le duplex
intégral (façon 1) demanderait la migration (verrou du § 4) pour 20 % d'un cœur et 13 Ko internes,
et ne se juge qu'après É1.

### Résultats d'É1 (22/12, 15 h 02 – 15 h 07, sur la 1.75C, avec le son)

Banc `APP_E1_ECHO_PROBE` (`livekit_trial/src/echo_bench.c`), réglages du propriétaire (volume 90 %,
micro 60 %, soit 15 dB sur l'ES7210), voix de synthèse du banc, seize parties jouées jusqu'au bout
(`e1-heard-run6-end-and-recap.txt`). Niveaux au micro 1, en dBFS :

| Partie | Au micro | En sortie de l'annuleur | Détecteur simple / strict (trames « voix ») | Coût |
|---|---|---|---|---|
| Silence | −65,7 | — | 0 / 0 sur 83 | — |
| Écho à 40 % | −46,2 | — | 85 / 27 sur 100 | — |
| Écho à 70 % | −38,7 | — | 89 / 64 sur 100 | — |
| Écho à 90 % | −31,8 (crête −16,1) | — | 91 / 74 sur 101 | — |
| Écho à 100 % | −29,7 (crête −14,5) | — | 258 / 218 sur 283 | — |
| Reconnaissance éco, écho à 90 %, 3 premières secondes | −35,6 | −45,2 | 85 / 42 sur 95 | 4,8 ms / 32 ms |
| Reconnaissance éco, écho à 90 % | −31,8 | −54,9 | 86 / 12 sur 171 | 4,8 ms / 32 ms |
| Reconnaissance éco, écho à 90 %, deux minutes | −32,3 | **−57,0** (99 % des trames sous −47) | **1 834 / 203 sur 4 085** (plus longue 1,5 s / 0,3 s) | 4,8 ms, 0 retard sur 3 830 |
| Reconnaissance haute performance, écho à 90 % | −32,0 | −56,2 | 85 / 16 sur 170 | 5,0 ms / 32 ms |
| **Communication éco, écho à 90 %** | −32,8 | **−77,5** (plus forte trame −64) | **0 / 0 sur 174** | 5,7 ms / 16 ms, 20,7 Ko internes |
| Communication éco, « la personne par-dessus » | −32,1 | −64,0 | 33 / 0 sur 243 | 5,7 ms / 16 ms |

Rien n'a saturé ; aucun morceau de l'annuleur en retard, aucune image du visage en retard. La
référence d'écho (lue avant l'amplificateur) est montée d'office de 27 dB par le banc.

**Ce que cela dit :**

1. **Le couplage est fort** : à 90 % le haut-parleur arrive au micro à −32 dBFS ; une voix à 30 cm
   au même gain arrive vers −50 à −60 (mesure du 21/12 à 24 dB, ramenée aux 15 dB d'usage). La
   voix de LIA est donc 20 à 30 dB plus forte que la personne **au micro**. C'est le cas général
   d'un petit appareil à haut-parleur voisin des micros, pas une anomalie.
2. **Le mode linéaire seul ne suffit pas ici** : 23 à 25 dB retirés (36 à 41 sur l'écho
   synthétique de la nuit : le petit haut-parleur déforme à fort volume, § 8), il reste la voix de
   LIA au niveau de la personne, et un détecteur s'y trompe 45 % du temps. Le verdict d'É0
   (« l'annuleur linéaire suffit à l'interruption à la voix ») ne tient donc pas sur l'acoustique
   réelle.
3. **Le mode à suppression du résidu fait le travail sur l'écho** : −77,5 dBFS, pas une détection
   en 174 trames, au volume d'usage, dans ce boîtier.
4. **Ce qui n'est pas mesuré : la voix de la personne à travers ce mode.** Les parties « la
   personne » de cette passe ne contiennent pas de voix nette (le micro y reste au niveau de la
   pièce, −65 dBFS, crête −46 ; la consigne était la couleur d'un point, trop discrète). On sait
   seulement qu'un son proche a relevé la sortie de −77,5 à −64. Références disponibles : sur la
   1.8 le 16/12, en mode « communication » avec réduction de bruit, la personne ressortait à −72
   pour un résidu à −96 (24 dB d'écart) ; l'essai synthétique de la nuit (§ É0) donne 25 à 30 dB
   d'écart en mode « full duplex », la voix étant elle-même atténuée de 20 à 30 dB pendant que
   les deux parlent. **Pour détecter une interruption, c'est l'écart qui compte**, pas le niveau :
   une fois LIA coupée, il n'y a plus d'écho et la voix repasse entière.
5. **Les contraintes du mode « communication » de la bibliothèque actuelle** : 35 % d'un cœur
   (pendant que LIA parle seulement, façon 2) et 20,7 Ko de mémoire interne, quand une session
   LiveKit descend déjà à 42 Ko libres (§ 5). Le mode « full duplex » d'Espressif fait la même
   chose pour 20 % et 12,7 Ko, mais demande de lever le verrou du § 4.

**É1b — ce qu'il reste à mesurer (une minute de la voix du propriétaire).** LIA (la voix du banc)
parle à 90 % ; la personne parle par-dessus à trois distances, les consignes ÉCRITES à l'écran ;
mode « communication » économique : niveau de la personne en sortie contre le résidu, trames
détectées, puis deux minutes d'écho seul dans ce mode (les deux minutes d'É1 ont été jouées sur le
mode linéaire). Verdict d'É2 ensuite, sur le mode à suppression du résidu.

### Résultats d'É1b (22/12, 17 h 40 – 17 h 44, sur la 1.75C, la voix du propriétaire)

Banc `APP_E1_ECHO_PROBE 3`, build `0804eb9e`, mêmes réglages (volume 90 %, micro 60 % = 15 dB),
consignes écrites à l'écran, joué en entier (`e1b-run1-part3.txt`). Mode « communication »
économique seul. Niveaux au micro 1, en dBFS ; les trames sont celles du détecteur (32 ms).

| Partie | Au micro | En sortie de l'annuleur (moyenne ; trames : médiane / 9 sur 10 sous / 99 sur 100 sous / la plus forte) | Détecteur simple (trames « voix », plus longue suite) | Détecteur strict |
|---|---|---|---|---|
| Pièce, rien ne joue | −78,6 (crête −61,7) | — | 0 sur 43 | 0 |
| Écho à 90 %, premières secondes | −32,0 | −76,3 ; −82 / −72 / −68 / −67 | 0 sur 97 | 0 |
| Écho à 90 % | −32,0 | **−74,5** ; −81 / −71 / −64 / −61 | **0 sur 244** | 0 |
| La personne par-dessus | −32,2 | **−65,0** ; −66 / −62 / −57 / −56 | 33 sur 331 (10 %), 180 ms | 0 |
| La personne seule (rien ne joue) | −64,8 (crête −45,0) | **−65,4** ; −71 / −61 / −57 / −55 | 21 sur 244 (8,6 %), 270 ms | 0 |
| La personne par-dessus, encore | −32,9 | **−65,1** ; −68 / −61 / −58 / −57 | 44 sur 382 (11,5 %), 270 ms | 0 |
| Écho à 90 %, juste après elle | −31,5 | −71,0 ; −79 / −67 / −61 / −59 | 7 sur 191 (3,7 %), 210 ms | 0 |
| Écho à 90 %, deux minutes | −32,3 | **−74,5** ; −82 / −71 / −63 / −60 | **52 sur 4 174 (1,25 %), 120 ms** | 0 |

Coût : 5,6 à 5,8 ms par morceau de 16 ms (36 % d'un cœur), aucun morceau en retard sur 7 826 ;
aucune image du visage en retard ni traversée pendant le banc ; mémoire interne libre 94 Ko avec
l'annuleur (plus bas 61,8 Ko), hors session.

**Ce que cela dit (mesuré) :**

1. **L'écho est retiré au volume d'usage, de façon stable** : 42,5 dB (de −32 à −74,5), deux
   minutes durant, soit 4 dB au-dessus du bruit de la pièce ce soir-là (−78,6).
2. **La voix de la personne n'est pas écrasée quand LIA parle en même temps** : ses trames
   fortes sortent au même niveau avec ou sans l'écho (99 sur 100 sous −57 ou −58 contre −57 ; la
   plus forte −56 ou −57 contre −55). L'essai synthétique de la nuit annonçait 20 à 30 dB
   d'atténuation en double parole : sur l'acoustique réelle, avec ce mode, il n'y en a pas.
3. **Pendant la double parole le résidu remonte** : la trame médiane passe de −71 (la personne
   seule) à −66 ou −68 (par-dessus LIA). Normal pour ce genre d'annuleur, et sans conséquence si
   c'est bien une interruption : LIA se tait, l'écho disparaît.
4. **L'écart entre la personne et le résidu est de 9,5 dB en moyenne** (−65,0 contre −74,5), de
   6 à 7 dB sur les trames fortes. **La barre des 15 dB que j'avais écrite pour É2 n'est pas
   atteinte** à ce réglage de micro et à cette distance.
5. **Un détecteur de voix simple, posé sur l'appareil, ne sépare pas assez** : il ne voit la
   personne que dans 9 à 11 % des trames, même sans aucun écho, parce que sa voix arrive basse
   (−65 dBFS en moyenne au gain choisi, trames fortes vers −56) ; et sur l'écho seul il n'est pas
   muet (1,25 % des trames en deux minutes, par suites de 120 ms au plus ; 210 ms juste après la
   personne). Les plus longues suites des deux cas se touchent (180 à 270 ms contre 120 à
   210 ms). **Ce qui limite ce détecteur est le niveau de capture, pas l'écho.** Le détecteur
   strict ne voit jamais la personne.

**Ce que cela ne dit pas :** ce que le fournisseur fait de ce signal. C'est lui qui reconnaît
aujourd'hui la voix de la personne, à ce même niveau, à chaque tour de parole ; un détecteur de
fournisseur demande en général une demi-seconde de parole avant de couper, et les suites sur
l'écho seul font 120 ms. Non mesuré non plus : le mode à 70 % de volume (7 dB d'écho en moins au
micro), ni avec un micro plus ouvert.

**Lecture (22/12, 18 h) : la façon 2 telle que je l'avais écrite (détecteur local) ne passe pas
É2 ; la façon 1 (duplex intégral, le fournisseur décide) devient la candidate**, et c'est celle
des produits comparables (§ 12 : xiaozhi laisse le micro ouvert à travers l'annuleur, réduction
de bruit et gain automatique coupés, et laisse le serveur couper). Le verdict se rend sur une
vraie session (É2 ci-dessous), pas sur ce banc.

**Le budget, mesuré le même jour dans deux vraies sessions** (17 h 47 et 17 h 49, voie LiveKit,
firmware `27802ea7`, journaux `normal-27802ea7-*.txt`) :

| | Cœur 0 | Cœur 1 |
|---|---|---|
| Libre en session | 27 à 43 % | 28 à 40 % |
| Qui tourne | décodeur 6 à 19 %, réception LiveKit 8 à 15 %, Wi-Fi 5 à 7,5 %, flux LiveKit 6 %, alimentation du micro 5 à 14 % | les yeux 33 à 40 %, encodeur Opus 22 à 35 %, pile réseau 3 à 4 % |

L'annuleur du mode « communication » demande 36 % d'un cœur : **il ne tient sur aucun des deux
tel quel.** Deux façons de lui faire de la place : les yeux à 30 images par seconde ou tenus
pendant toute la conversation, « LIA parle » compris (le propriétaire l'a accordé le 22/12 pour
« à l'écoute » et « vous parlez » : à étendre avec lui), ce qui rend 15 à 18 points au cœur 1 ; ou
le mode « full duplex » de la bibliothèque récente (20 % d'un cœur, 12,7 Ko internes, mesuré en
É0), qui demande de lever le verrou du § 4. Mémoire interne : le plus bas d'une session est de
41,9 à 44,9 Ko, l'annuleur en prend 20,7.

**É2 redéfinie — une vraie session en duplex intégral, à l'initiative du propriétaire.** Un
réglage de construction (essai, jamais le comportement par défaut) : la réception à quatre voies
du banc dans la capture de la voix, la référence d'écho montée de 27 dB, l'étage d'entrée en
mode « communication » (micro + référence), le micro laissé ouvert pendant que LIA parle, les
yeux à 30 images par seconde pendant la conversation. À mesurer sur une session de cinq minutes :
combien de fois LIA se coupe toute seule (fausse interruption), combien d'interruptions à la
voix réussissent sur combien de tentatives, images et morceaux en retard, mémoire. Deux
variantes à jouer : avec et sans le gain automatique (il remonte aussi le résidu). Passe si LIA
ne se coupe pas seule et si la personne la coupe à la voix ; sinon on essaie le mode « full
duplex » récent avant de conclure.

## 8. Limites et risques

- Le boîtier aluminium et le petit haut-parleur : couplage inconnu avant É1 (le bip du banc au
  volume 70 a été jugé faible).
- Un petit haut-parleur déforme : la part non linéaire de l'écho échappe à un annuleur linéaire
  (modes « reconnaissance ») ; les modes « communication » et « full duplex » la traitent.
- Les fausses interruptions (LIA se coupe sur son propre écho) et les interruptions manquées (il
  faut hausser la voix) se règlent sur un seuil : c'est É1 qui dit s'il existe un bon réglage.
- Le mode « full duplex » d'Espressif est jeune (2.4.3) et ses anciens modes seront retirés en
  3.1 : la migration reviendra un jour, avec ou sans nous.

## 9. Les décisions du propriétaire (22/12, 0 h 44 : « ok pour tout »)

1. **L'ordre** : É0 avant les yeux : oui.
2. **L'interruption à la voix d'abord** (façon 2), le duplex intégral ensuite si le banc le
   justifie : oui.
3. **Les mesures** : « ok pour toutes les mesures nécessaires ». É1 demande sa présence et du son :
   le banc l'attend, jamais lancé sans lui ni la nuit.
4. **La 1.8** : elle a aussi une référence (interne à l'ES8311) ; elle reste en alternat tant qu'il
   ne demande pas de la mesurer.
5. **Le banc sonore** (22/12, 11 h 12) : « ok pour le banc sonore ». É1 se fait de jour, lui
   présent ; c'est lui qui lance la partie sonore (le bouton BOOT).
6. **Les yeux en conversation** (22/12, 11 h 33) : « si pour faire le full duplex les yeux doivent
   rester un peu plus immobiles ou descendre à 30 FPS pendant "à l'écoute" et "vous parlez" ca me
   va ». Une marge accordée pour les états d'écoute, à prendre seulement si la mesure la réclame
   (elle ne la réclame pas pour l'interruption à la voix ; elle servirait au duplex intégral sur
   la voie LiveKit, où l'encodeur et l'annuleur tournent en même temps que le dessin).
7. **Le « non » refusé** (22/12, 15 h 41), après une première lecture d'É1 qui concluait « pas de
   full duplex au volume d'usage » : « je suis très déçu de ton expertise sur le full duplex.
   C'est forcément quelque chose qui se gère intelligemment. Cela gâche le naturel des échanges.
   peut être manque tu de recul, de documentation sur internet ? » Lecture retirée ; les sources
   relues (§ 12) ; l'objectif reste l'interruption à la voix, puis le duplex intégral.
8. **Le duplex intégral** (22/12, 18 h 07), après les résultats d'É1b : « le vrai full duplex est
   la vraie solution, on s'appuie sur des solutions professionnelles qui gèrent ca correctement
   (elevenlabs, fishaudi, openai, google, ...) ». La façon 1 du § 6 est la cible ; le détecteur
   local de la façon 2 est abandonné. Sa question (« avec cette solution encore besoin de faire
   de la place au processeur ? ») : oui, l'annuleur reste sur l'appareil chez tous (§ 12).
9. **L'ordre pour faire la place** (22/12, 18 h 22), entre trois pistes (1 : les yeux à 30 images
   par seconde pendant la conversation ; 2 : la bibliothèque récente d'Espressif, 20 % au lieu
   de 36 % ; 3 : l'encodeur audio, 22 à 35 % d'un cœur avec les réglages par défaut du kit) :
   « je préconise plutot 1 puis 3 puis éventuellement 2. Il faut garder de la marge si on
   souhaite faire évoluer l'application (améliorer animations ou leur rendu, implémenter wake
   word, etc...) ». L'essai É2 se construit donc avec la piste 1 ; la piste 3 s'instruit
   ensuite ; la piste 2 seulement s'il le faut. **La marge est un critère du verdict** : une
   solution qui tient en laissant les cœurs pleins ne passe pas.

## 10. Taille

É0 et É1 reprennent des outils qui existent (banc de charge, sondes du 16/12, banc hors dépôt du
21/12) : de l'ordre du banc de la 1.75C du 21/12, une soirée de travail pour les deux, dont une
dizaine de minutes de la voix du propriétaire. L'intégration (É3) n'est pas chiffrée : elle dépend
du verdict et du mode retenu, et aura son plan.

## 11. Journal

- 22/12, 0 h 13 – 0 h 40 : préparation (journal du 16-17/12 relu, schéma, exemple Waveshare,
  sources de xiaozhi et documentation d'Espressif lues, registre des composants interrogé).
- 22/12, 0 h 44 : décisions du propriétaire (§ 9). Suite : É0.
- 22/12, 0 h 50 – 1 h 15 : **É0 FAIT** (résultats au § 7). Sonde `aec_cost_probe.c` ajoutée au
  firmware (éteinte en usage), banc hors dépôt pour esp-sr 2.6.2. Erreur de mesure vue et
  écartée : le compteur de temps d'une tâche ne s'avance qu'aux changements de tâche, la part
  fiable est celle du recensement par cœur (deux recensements perdus par la console, couverts par
  le temps écoulé sur le cœur 0, libre). L'appareil a été remis au bit près sur `8db0575b`
  (binaires sauvegardés avant, `LIA-sauvegardes\companion\bin\8db0575b\`) : réglages et lien
  conservés. Suite : É1, avec le propriétaire (du son, sa voix).
- 22/12, 11 h 12 – 11 h 33 : le propriétaire demande « full duplex ou pas alors ? », donne son
  accord pour le banc sonore, et accorde des yeux plus calmes ou à 30 images par seconde en
  écoute si le full duplex le demande (§ 9, points 5 et 6).
- 22/12, 11 h 15 – 12 h 20 : **le banc sonore É1 construit, et sa partie silencieuse jouée**
  (`livekit_trial/src/echo_bench.c`, interrupteur `APP_E1_ECHO_PROBE` : 1 le banc, 2 sa
  répétition sans son ; trois parties pures tenues par des tests d'hôte écrits d'abord :
  `sound_meter` les niveaux, `voice_like` la voix du banc, `frame_places` l'emplacement des
  voies). Ce que la partie silencieuse a établi sur la 1.75C, amplificateur coupé, deux passes
  identiques (`e1-silent-part-run1.txt`, `-run2.txt`) :
  - **Le convertisseur désigne lui-même ses voies** : chaque entrée montée seule à 37,5 dB,
    l'emplacement qui suit est le sien. Trame lue en 2 × 32 bits : la référence d'écho (MIC3)
    à l'emplacement 0 (+12,5 dB sur son seul bruit), le micro 1 à l'emplacement 1 (+33 dB), le
    micro 2 à l'emplacement 3 (+34 dB), MIC4 (inutilisé) à l'emplacement 2. C'est l'ordre
    « RMNM » de l'exemple Waveshare, mesuré et non plus supposé.
  - **La référence est prise AVANT l'amplificateur** : elle suit le volume du codec,
    amplificateur coupé, sans qu'aucun micro ne la suive (ressemblance 0,01 à 0,06 ; un bruit de
    la pièce a monté les deux micros de 12 dB pendant un pas sans leur ressembler).
  - **Elle arrive 30 dB sous la sortie du codec** : à 100 % de volume, −52,1 dBFS en niveau et
    −35,3 dBFS en crête à gain nul, soit 40 dB seulement au-dessus du bruit de son entrée. Sans
    gain, l'annuleur n'aurait qu'une référence bruitée : le banc la monte d'office (27 dB ici,
    crête amenée à −8 dBFS au volume maximal), gain calculé sur la crête réellement mesurée.
    C'est un réglage que l'intégration devra reprendre.
  - Plancher des micros au gain d'usage (+15 dB, niveau 60 de la personne) : −72 dBFS, bureau
    calme.
- 22/12, 12 h 21 – 15 h 01 : **la partie sonore attend, puis part de travers.** Premier appui
  sur BOOT vers 13 h 50 : le banc commençait par trois secondes de silence, un second appui (qui
  valait « arrêt ») l'a coupé. Corrigé : un appui lance une voix douce aussitôt, seul un appui
  long arrête. Entre-temps l'appareil a reçu sa batterie (reconnue : 87 %, puis 100 %, en
  charge). À 14 h 59 le propriétaire, qui n'attendait pas le banc à ce moment-là : « pourquoi le
  mode écoute active ne fonctionne plus et il y a des sons étranges ? » Le build de mesure coupe
  la voix et prend le bouton BOOT : c'était dit trop discrètement. Passe interrompue à la partie
  14 par un arrêt de l'appareil (PWR long).
- 22/12, 15 h 02 – 15 h 07 : **É1 joué jusqu'au bout** par le propriétaire (« ok j'ai joué le
  banc »). Résultats au § 7. Les parties « la personne » ne contiennent pas de voix nette.
- 22/12, 15 h 37 : **première lecture, fausse par sa portée** : « full duplex : non au volume
  d'usage ». Elle jugeait le seul mode linéaire, contre un niveau de voix repris du 21/12, et
  écartait le mode « communication » sur la foi de l'essai synthétique de la nuit.
- 22/12, 15 h 41 : le propriétaire refuse ce « non » (§ 9, point 7).
- 22/12, 15 h 45 – 16 h 00 : **sources relues** (§ 12), lecture retirée, chiffres relus : le mode
  à suppression du résidu retire l'écho au volume d'usage sans fausse détection ; ce qui manque
  est une mesure (É1b), pas une capacité. Leçon gardée en mémoire : pas de verdict négatif avant
  d'avoir regardé comment font les produits comparables, ni sur une mesure manquante.
- Suite : É1b (une minute, consignes écrites à l'écran), à l'initiative du propriétaire ; puis le
  verdict d'É2 et le plan d'intégration (façon 2, mode à suppression du résidu ; la levée du
  verrou du § 4 pour le mode « full duplex » d'Espressif se décide avec les chiffres d'É1b).
- 22/12, 15 h 59 : le propriétaire : « ok, fais tous les tests nécessaires pour le full-duplex ».
- 22/12, 16 h 00 – 16 h 26 : **banc É1b construit et flashé** (`APP_E1_ECHO_PROBE 3`, build
  `0804eb9e`, gardé dans `bin\bench-e1b-0804eb9e`). Trois minutes et demie : l'écho à 40 % puis à
  100 %, puis le mode « communication, coût réduit » (linéaire + suppression du résidu) seul :
  l'écho à 90 %, la personne par-dessus à 90 % (deux fois douze secondes), la personne seule,
  l'écho après elle, puis deux minutes d'écho. L'écran écrit « Parlez » ou « Silence » ; un appui
  sur BOOT lance, un appui long arrête. Prêt à 16 h 25 min 46 s ; la voix est coupée dans ce
  build, l'écoute active ne marche pas tant qu'il est sur l'appareil (dit au propriétaire).
- 22/12, 16 h 26 – … : **le banc attend l'appui du propriétaire** (le visage vit pendant
  l'attente : 3 544 images à la minute, aucune traversée par le balayage, aucune en retard). Le
  firmware normal est remis dès la fin du banc. La première écoute série s'est arrêtée à son
  délai (50 minutes, 17 h 16) sans appui ; relancée pour quatre heures sans redémarrer
  l'appareil (`e1b-run1-part3.txt`). Le firmware normal qui le remplacera est prêt
  (`bin\27802ea7`) ; l'arbre est revenu en configuration d'usage (`APP_VOICE_ENABLED 1`,
  `APP_E1_ECHO_PROBE 0`) : pour rejouer un banc, repasser à 0 et 3, ou reflasher
  `bin\bench-e1b-0804eb9e`.
- 22/12, 16 h 05 – 17 h : **les sessions à problèmes de l'après-midi, lues en production
  (lecture seule)**, et la demande qui en sort. Une ouverture accordée à 14:52:34 UTC n'a jamais
  été fermée par l'appareil ; ses deux ouvertures suivantes ont été refusées (une session par
  compte), jusqu'à ce que le propriétaire la ferme depuis LIA. Wi-Fi à son bureau : −72 à −88 dBm
  à chaque démarrage depuis le 21/12 (la radio ne dort pas en session, lu dans `net.c`) : premier
  suspect de la voix hachée, sans journal de l'appareil pour le prouver. Sa demande : « le
  démarrage d'une écoute ferme systématiquement toute session d'écoute en cours (sur le device
  ou ailleurs). Le device est prioritaire. » Fait le jour même, des deux côtés : LIA (une
  ouverture par clé d'appareil ferme la session du compte : ADR-424, amendement du 22/12) et
  l'appareil (une fin restée sans réponse est renvoyée avant l'ouverture suivante :
  `lia_client/door_orphan`). Ni l'un ni l'autre n'est déployé ou joué sur l'appareil à cette heure.
- 22/12, 17 h 40 – 17 h 44 : **É1b joué en entier par le propriétaire** (« ok banc terminé »).
  Résultats et lecture au § 7. À un cheveu près, le banc était reflashé en plein passage : la
  vérification « le banc n'a pas commencé » faite juste avant de flasher l'a montré en cours
  (partie 7 sur 9), rien n'a été touché. À garder : relire le journal de l'appareil juste avant
  tout flash, même après une heure d'attente.
- 22/12, 17 h 45 : **firmware normal remis** (`27802ea7`, flashé depuis
  `LIA-sauvegardes\companion\bin\27802ea7`, empreintes vérifiées). Démarrage lu : gestionnaire
  d'alimentation trouvé, balayage de la dalle suivi (un rafraîchissement toutes les 16 931 µs),
  aucune image traversée ni en retard, Wi-Fi à −75 dBm.
- 22/12, 17 h 47 et 17 h 49 : **deux vraies sessions ouvertes par le propriétaire**, les
  premières avec un journal de l'appareil depuis le début (`normal-27802ea7-boot-and-three-
  minutes.txt`, `normal-27802ea7-sessions-from-17h49.txt`). Ouvertures en 1,8 à 2,0 s, fins
  répondues par LIA (200), le visage calé sur le balayage pendant la session (0 à 2 images
  traversées sur 2 700 à 3 100 par minute, 0 à 1 en retard). Charge des deux cœurs en session :
  tableau du § 7. Une capture série de quatre heures tourne pour les sessions suivantes.
- 22/12, 18 h 07 – 18 h 22 : **le propriétaire fixe la direction et l'ordre** (§ 9, points 8 et
  9) : le duplex intégral ; pour la place, « 1 puis 3 puis éventuellement 2 », en gardant de la
  marge. Les documentations des fournisseurs lues à sa question (§ 12) : l'annuleur reste sur
  l'appareil chez tous.
- 22/12, 18 h 22 – 18 h 43 : **le réglage d'essai construit** (`VOICE_FULL_DUPLEX_TRIAL`, tests
  d'abord pour les parties pures). Ce qu'il change, sur une carte qui donne le signal du
  haut-parleur à côté de ses micros (profil `echo_reference`, la 1.75C seule) et sur la voie
  LiveKit : les trames lues avec la référence (`board/record_format` : « RMNN », deux voies de
  32 bits ; la référence montée de 27 dB, `AUDIO_REFERENCE_GAIN_DB`) ; l'étage d'entrée
  « communication » d'ESP-SR, annuleur `AEC_MODE_VOIP_LOW_COST` (`voice_capture.c`) ; le micro
  qui n'est plus fermé quand LIA parle ; les yeux tenus à 30 images par seconde pendant la
  session (`cadence_hold`, `display_out_hold_slow_rate`, `voice_link_full_duplex`) ; et, parce
  que l'annuleur tourne dans la tâche qui alimente l'étage d'entrée et qu'à côté du réseau elle
  décrochait (16-17/12), l'alimentation passée sur le cœur des yeux (sous eux) et l'encodeur
  Opus sur le cœur du réseau. Réglage 2 : l'annuleur seul. Hors essai (0), rien ne change.
- 22/12, 18 h 43 – 18 h 45 : **É2, premier passage (réglage 1, build `fbc19d64`) : planté au
  bout de quinze secondes de session**, ouverte par le propriétaire dès le flash. Ce qui a
  marché (journal `trial-fd1-fbc19d64-boot.txt`) : les trois entrées du convertisseur en mode
  TDM, les trames « RMNN », la chaîne `AEC(VOIP_LOW_COST) → NS → AGC`, la lecture à 16 bits dans
  des cases de 32, la cadence tenue, la voix de LIA arrivée, un tour relayé, le doigt qui coupe.
  Ce qui a cassé : à 50 s le chien de garde des tâches abat l'appareil, `main` et `net` (cœur 0)
  n'ayant plus eu la main ; la tâche interrompue est **`aenc_0`, l'encodeur Opus**, et l'étage
  d'entrée dit son tampon plein 19 ms avant. Lecture : sur le cœur du réseau, l'encodeur, qui
  encode désormais un signal continu (plus de silence pendant que LIA parle), prend tout ce qui
  reste et affame les tâches de fond. Aucune ligne de charge n'a pu sortir pendant la session
  (elles viennent de `main`). Au redémarrage, la session laissée ouverte a été fermée d'office
  (« ended first (device_restart) » : première preuve sur l'appareil de `door_orphan`).
  Firmware normal `27802ea7` remis à 18 h 49, vérifié.
- **Ce que ce passage établit :** la piste 1 seule ne suffit pas ; le budget que j'avais posé
  comptait l'encodeur à son coût « silence » (22 % d'un cœur) pendant que LIA parle, alors
  qu'en duplex il encode en continu (44 à 48 % sur une voix, mesure du 18/12). C'est la piste 3
  du propriétaire, à instruire maintenant : ce que coûte l'encodeur selon ses réglages (banc
  silencieux et gratuit), et ce que le kit lui demande réellement.
- 22/12, 18 h 50 – 19 h 03 : **piste 3, le banc de l'encodeur** (`APP_E3_OPUS_COST_PROBE`,
  `livekit_trial/src/opus_cost_probe.c`, build `b68500c5`, journal `e3-opus-cost-run1.txt`,
  silencieux, gratuit, quatre minutes). Seize réglages d'Opus, chacun sur une voix, un bruit
  faible et le silence, deux fois (pile en PSRAM comme en session, puis en mémoire interne).
  Tableau complet dans COMPANION_QUALITY.md § J. **Le coût est celui du MODE d'Opus** : en mode
  « voix » (celui du kit, sous 80 kbit/s environ) une trame de voix prend 8,0 à 8,6 ms sur 20,
  soit 40 à 43 % d'un cœur, et 19 % sur le silence ; en mode « audio » ou « faible délai » (et
  en mode « voix » à 90 kbit/s, où Opus change de codeur de lui-même) 11 à 13 % et 8 à 9 %.
  Trois fois moins, au même débit sur le réseau. Ce qui ne change rien : la place de la pile
  (mon hypothèse du moment, écartée par la mesure : 41,8 contre 40,3 %), la durée de trame à
  20 ms près, le « silence non envoyé ». Ce qui aggrave : la complexité (78 % à 3).
- 22/12, 19 h 03 – 19 h 10 : **l'encodeur des sessions ouvert en mode « faible délai » à
  32 kbit/s** (`VOICE_ENCODER_LOW_DELAY`, `voice_media.c` : l'ouverture de l'encodeur par le
  kit est détournée à l'édition de liens, comme l'était déjà celle du décodeur ; seul
  l'encodeur du kit est touché, reconnu à son fil d'exécution). Build normal `b19dfc53`
  (alternat inchangé, réglage d'essai à 0), flashé à 19 h 09, démarrage vérifié. **Gain attendu
  dès l'alternat** : l'encodeur passe de 19-40 % à 9-13 % du cœur des yeux. **À valider par une
  session du propriétaire** : LIA le comprend-elle aussi bien, et que dit le journal de la part
  de `aenc_0`. Ensuite seulement : rejouer É2 (duplex intégral) avec cet encodeur.
- 22/12, 19 h 10 – 19 h 13 : **validé par une session de 41 s du propriétaire** (« ok ca
  fonctionne bien », et, à juste titre : « pas de tentative de full duplexe là, impossible de
  l'interrompre par la voix » : ce build restait en alternat). Journal
  `normal-b19dfc53-sessions-from-19h10.txt` : « the microphone's encoder: Opus in its low-delay
  mode, 32000 bit/s (opened) » ; `aenc_0` à 12,4 %, 17,3 % et 17,7 % du cœur 1 sur trois
  fenêtres de quinze secondes, contre 22 à 35 % dans les deux sessions de 17 h 47 ; le cœur 1
  libre à 34-48 % (28-40 % avant), les yeux à 37-46 %.
- 22/12, 19 h 13 – 19 h 17 : mutants des deux parties pures de l'essai (`cadence_hold`,
  `record_format`) : 15 sur 15 tués. **Essai de duplex intégral reconstruit avec cet encodeur**
  (réglage 1, build `dc210f32`, `bin\trial-fd1-dc210f32`), flashé à 19 h 17 l'appareil au
  repos. Budget attendu : cœur 0 = réseau et décodeur (40 à 48 % quand LIA parle) + encodeur
  (13 à 18 %) ; cœur 1 = les yeux à 30 images par seconde (~20 %) + l'alimentation du micro avec
  l'annuleur (36 %) et la réduction de bruit et le gain (10 à 22 %). **Deux fautes de ma part
  ici.** (a) Ce budget reprenait le chiffre de la réduction de bruit mesuré en alternat, où plus
  de la moitié des trames sont du silence : sur un son réel elle coûte 21 % (mesuré une heure
  plus tard, ci-dessous, et déjà noté dans `constants.h` le 17/12 : « 25-26 % of core 0 on the
  room's sound »). (b) Aucune consigne n'avait été donnée au propriétaire au moment du flash :
  seulement « l'essai est flashé ».
- 22/12, 19 h 18 – 19 h 19 : **première session du réglage 1 avec l'encodeur économe : 5 s**,
  arrêtée au bouton par le propriétaire quatre secondes après les premiers mots de LIA (raison
  non dite, demandée). Journal `trial-fd1-dc210f32-session1.txt` : la chaîne est montée comme
  prévu (trames RMNN, annuleur puis réduction de bruit puis gain, cadence tenue lente, encodeur
  « faible délai »), pas de plantage, mais **l'alimentation du micro a pris tout son temps** :
  351 trames de 16 ms nourries en 16,06 ms chacune en moyenne (31,8 ms au plus), 27 ticks cédés
  aux tâches du dessous, et la protection de cadence du visage s'est déclenchée d'elle-même
  (« the core keeps it slow »). Session trop courte pour un relevé par cœur (un toutes les
  15 s). Firmware normal `b19dfc53` remis à 19 h 24.
- 22/12, 19 h 25 – 19 h 38 : **banc É4, le coût de la chaîne du micro réglage par réglage**
  (`APP_E4_AFE_COST_PROBE`, `livekit_trial/src/afe_cost_probe.c`, build `daf1dc38`, journal
  `e4-afe-cost-run1.txt`, silencieux, gratuit, quatre minutes ; firmware normal remis à
  19 h 38). La chaîne d'une session, faite et nourrie comme en session, sur des trames
  synthétiques (la voix de LIA en référence, son écho, une personne par-dessous, un peu de
  bruit), neuf réglages, sur le cœur 0 libre puis sur le cœur du visage sous le visage tenu à sa
  cadence lente. Tableau complet dans COMPANION_QUALITY.md § K. Part d'un cœur : **en usage
  (réduction de bruit + gain, sans annuleur) 20,1 % ; annuleur seul 36,0 % ; annuleur + gain
  38,5 % ; annuleur + réduction de bruit 57,3 % ; les trois (le réglage 1) 58,6 %.** La
  réduction de bruit pèse donc 20 à 21 points à elle seule, le gain automatique 1,3 à 2,5. Un
  filtre plus court (2 au lieu de 4) et la mémoire « plutôt interne » ne changent rien (36,3 %
  et 35,4 %). La chaîne avec annuleur prend 21,6 Ko de mémoire interne à sa création, contre
  9,8 Ko pour la chaîne actuelle (lectures faites juste après la création : chacune peut
  compter les 8 Ko de pile de la tâche qui l'a faite ; l'annuleur seul : 20,7 Ko à É0). Sur le
  cœur du visage (visage au repos tenu lent : 12 à 17 % de ce cœur) : le réglage 1 prend 53 %
  du cœur et 30 de ses 595 trames arrivent en retard ; l'annuleur seul 33 %, aucune en retard,
  52 % du cœur libre ; l'annuleur + gain 35 %, une en retard, 49 % libre.
- **Ce que cela établit :** le réglage 1 ne tient pas à côté du visage d'une session (59 % + le
  visage + le réseau qui déborde sur ce cœur) ; **le candidat est l'annuleur seul** (le réglage
  des produits de référence, § 12), à 36 %, ou avec le gain à 38,5 % si le fournisseur entend
  la personne trop bas. La réduction de bruit ne retire de toute façon pas un reste de voix (elle
  vise les bruits stables) : la laisser ne coûte rien contre les coupures intempestives.
  **Reste inconnu : la part du visage d'une session à 30 images par seconde** (le visage au
  repos ne la donne pas) ; la prochaine session la dira.
- 22/12, 19 h 40 – 19 h 46 : **réglage 2 (annuleur seul) construit avec des relevés rapprochés**
  pour qu'une session courte suffise : en essai, recensement par cœur toutes les 5 s en session
  (15 s en usage), état de l'alimentation du micro toutes les 5 s, chiffres de l'écran et de la
  mémoire toutes les 10 s (`VOICE_TRIAL_REPORT_EVERY_MS`, `APP_TRIAL_STATS_PERIOD_MS`), le tout
  sous `#if VOICE_FULL_DUPLEX_TRIAL` : rien ne change dans le firmware d'usage. Réglage 3 ajouté
  (annuleur + gain). Build `7698a2dd` (`bin\trial-fd2-7698a2dd`), flashé à 19 h 46 l'appareil au
  repos, démarrage vérifié. **Consigne donnée au propriétaire à 19 h 47** : au moins une minute,
  une réponse longue, la couper à la voix trois ou quatre fois, la laisser finir une fois sans
  rien dire, puis BOOT ; dire les coupures réussies, les coupures que LIA se fait seule, une
  voix hachée, une compréhension moins bonne.
- 22/12, 19 h 52 – 19 h 55 : **deux sessions du propriétaire sur le réglage 2** (47 s puis
  123 s ; journaux `trial-fd2-7698a2dd-session1.txt`, complet, et `-session2.txt`, ses douze
  dernières secondes seulement : ma capture n'était pas relancée, faute de ma part). Ce que
  l'appareil dit : la chaîne est celle prévue (« AEC(VOIP_LOW_COST) » seul), **aucun plantage,
  aucune image en retard, aucun tick cédé** (un seul sur 7 763 trames à la seconde session),
  LIA comprend la personne (huit tours relayés et trois recherches en 47 s). Ce que l'appareil
  ne dit pas : si les coupures à la voix ont réussi et si LIA s'est coupée seule (c'est le
  fournisseur qui décide ; **le récit du propriétaire est attendu**).
  **Les ressources, relevées toutes les 5 s en session** (alternat `b19dfc53` de 19 h 10 entre
  parenthèses) :
  - cœur du visage : alimentation du micro avec l'annuleur 42,5 à 48,3 % (le banc donnait 33 à
    36 % cœur 0 au repos : en session les deux cœurs se gênent), visage à 30 images par seconde
    22 à 29 % (à 60 : 37 à 46 %), pile réseau 3 à 4 % ; **libre 22 à 33 %** (34 à 48 %) ;
  - cœur du réseau : encodeur 18 à 21 % (il encode en continu), décodeur 6 à 21 %, réseau et
    SDK 20 à 30 % ; **libre 12 à 38 %, 12 à 23 % dans les fenêtres où LIA parle** (32 à
    42 %) ;
  - **mémoire interne libre : 22,5 à 23,0 Ko, plus gros bloc 8,2 Ko** (49,1 Ko, plus gros bloc
    31,7 Ko) : la session en duplex prend 26 Ko de plus ;
  - une trame du micro : 9,0 à 10,5 ms en moyenne pour 16 (59 à 60 %), 28 ms au plus ;
  - écran : 30 images par seconde tenues, 8,3 à 9,5 ms par image, 0 en retard, 0 ou 1
    balayage croisé par fenêtre de dix secondes.
  Observation à suivre, non propre au duplex : la sonde de la batterie monte de 34 à 39 °C en
  une minute de session (38,5 °C aussi en alternat à 19 h 12) et lisait 42 °C après trois
  minutes cumulées.
- **Lecture, la marge étant un critère du verdict (décision 9) :** le duplex intégral avec la
  bibliothèque actuelle **tient, sans marge** : 12 à 23 % du cœur du réseau quand LIA parle, et
  la moitié de la mémoire interne de l'alternat avec un plus gros bloc de 8 Ko. Ce n'est pas un
  état à livrer tel quel si l'application doit grandir. Ce qui rendrait la marge, dans l'ordre
  du propriétaire, c'est **la piste 2** : l'annuleur « full duplex » de la bibliothèque récente,
  mesuré sur cette carte à 20,1 % d'un cœur au lieu de 36,0 % et 12,7 Ko de mémoire interne au
  lieu de 21 (§ 7, É0), ce qui permettrait aussi de remettre l'encodeur à côté des yeux et de
  rendre 19 points au cœur du réseau. Le verrou (§ 4) est plus étroit que je ne l'avais écrit :
  dans `esp_capture` 0.7.11, **un seul fichier** se sert de la bibliothèque
  (`impl/capture_audio_src/capture_audio_aec_src.c`, la source à annuleur d'Espressif, que le
  firmware n'utilise pas : il a la sienne). Une copie locale de ce composant au verrou relâché
  est donc une dette petite ; le vrai travail est de porter notre capture sur le nouveau
  pipeline et de **revalider l'alternat sur les deux cartes**, puisque la bibliothèque change
  sous lui. À décider par le propriétaire, après son récit des deux sessions.
- 22/12, 19 h 56 : l'arbre remis en configuration normale (réglage d'essai à 0, bancs à 0) et
  reconstruit : build `9eb7a803` (`bin\9eb7a803`), **différent de `b19dfc53`** (les sources
  d'essai et de banc ajoutées sous `#if` déplacent des lignes), **jamais flashé**. L'appareil
  porte le réglage 2 (`7698a2dd`) tant que le propriétaire essaie.
- 22/12, 20 h 02 – 20 h 07 : suite hôte entière : 70 fichiers, verte. **L'appareil ne dit pas
  qui a coupé qui** (sur cette voie il ne lit du fournisseur que les recherches, la fin de
  session et les erreurs) : ajouté au build d'essai seulement, un journal de conversation —
  qui ouvre chaque prise de parole (« words begin: the agent's / the person's »), quand la voix
  de LIA s'entend et cesse (« the agent's voice: heard / over », sa traîne de 400 ms comprise,
  lu toutes les 100 ms), et le TYPE de chaque message de l'agent que l'appareil ne traite pas
  (un mot du protocole, jamais son contenu), compté en fin de session. Build `774ccfb0`
  (`bin\trial-fd2-774ccfb0`), flashé à 20 h 06 l'appareil au repos, démarrage vérifié. La
  prochaine session dira donc combien de fois LIA a été coupée, et en combien de temps.
  Mémoire interne au repos après les deux sessions en duplex : 78,0 Ko libres, plus gros bloc
  23,6 Ko (au démarrage : 87 Ko et 35 à 47 Ko ; après deux sessions en alternat le même soir :
  84,0 Ko et 31,7 Ko) ; pendant la session elle était la même aux deux sessions (22,7 Ko) : pas
  de fuite qui grandisse d'une session à l'autre, à ce que deux sessions montrent.
- 22/12, 20 h 15 – 20 h 16 : **troisième session du propriétaire sur le réglage 2, 41 s, avec le
  journal de conversation** (`trial-fd2-774ccfb0-session1.txt`) ; **son verdict à l'oreille,
  20 h 16 : « tout s'est bien passé »**. Ce que le journal montre, de son côté :
  - **trois fois, des mots de la personne sont apparus pendant que la voix de LIA s'entendait**
    (0,4 s, 3,2 s et 1,8 s après le début de sa phrase), et sa voix a cessé ensuite : « over »
    0,55 s, 0,39 s et 2,1 s après ces premiers mots, soit, la traîne de 400 ms du portillon
    retirée (et lue toutes les 100 ms), dans les 0,2 s dans deux cas et au bout de 1,7 s dans
    le troisième ;
  - **une réponse de 4,3 s est allée à son terme sans qu'aucun mot « de la personne » n'apparaisse**
    pendant qu'elle sonnait : sur ce tour, le fournisseur n'a pas pris le reste d'écho pour une
    parole ;
  - deux coupures au doigt (« the voice cut short (told) »), fin par double appui ;
  - aucun message de l'agent que l'appareil ne traite pas : le fournisseur ne publie rien de
    ses coupures sur cette voie, le journal de conversation est donc la seule trace ;
  - ressources identiques aux deux premières sessions : cœur du visage libre 23 à 30 % (46 % la
    première fenêtre), alimentation 44 à 47 %, visage 22 à 28 % ; cœur du réseau libre 13 à
    29 % ; mémoire interne libre 22,2 Ko, plus gros bloc 8,2 Ko ; 0 ou 1 image en retard et 0 ou
    1 balayage croisé par fenêtre de dix secondes ; un tick cédé sur 2 621 trames.
  Limite de cette lecture : le journal ne sait pas si chacune des trois apparitions était une
  coupure voulue ; c'est le récit du propriétaire qui le dit, et il est bon.
- **État du verdict au 22/12, 20 h 20.** Le duplex intégral **fonctionne** sur la 1.75C avec la
  bibliothèque actuelle : sur la troisième session (41 s), par son récit et par le journal, la
  personne coupe LIA à la voix et LIA va au bout d'une réponse sans se couper ; sur les trois
  (3 min 30 en tout), elle comprend la personne à travers l'annuleur seul et rien ne plante.
  Les deux premières sessions n'ont pas été racontées, et c'est peu de temps de parole pour
  dire qu'elle ne se coupe jamais seule. Il **ne laisse pas de marge** (tableau ci-dessus).
  Reste à décider par le propriétaire : la piste 2 pour rendre la marge, avant d'en faire le
  comportement de la 1.75C.
- 22/12, 20 h 21 : **le propriétaire, sur la piste 2 : « Si Expressif est simple, sans risque et
  fonctionnel, ca peut valoir le coup de l'intégrer si ca apporte plus de marge et un
  fonctionnement optimal ».** Un feu vert sous quatre conditions, à établir par la mesure avant
  toute intégration au dépôt.
- 22/12, 20 h 22 – 20 h 55 : **É5, la bibliothèque récente (esp-sr 2.6.2) dans NOTRE firmware**,
  dans une copie de travail hors du dépôt et hors du dossier synchronisé
  (`C:\Users\jgouv\LIA-worktrees\companion-sr26`, build à part
  `C:\Espressif\builds\lia-companion-sr26`).
  - **Le verrou tombe comme prévu.** Une copie locale d'`esp_capture` 0.7.11
    (`vendor/espressif__esp_capture`, une ligne changée : `esp-sr: '>=2.1.5'`) désignée par
    `override_path` dans le manifeste de `voice_link`, et `espressif/esp-sr: "2.6.2"` : le
    gestionnaire de composants résout du premier coup (« Using component placed at … for
    dependency "espressif/esp_capture" (introduced by component "livekit/livekit") »). Tout le
    reste garde sa version ; `esp-dsp` sort, `esp-dl` 3.3.13 et `cjson` entrent.
  - **Le firmware normal compile** contre elle, la source à annuleur du kit comprise ; trois
    avertissements, tous le même (`esp_afe_handle_from_config` rend désormais un pointeur
    `const`) : trois mots à ajouter. Flash : 3 366 496 octets contre 3 123 152 (+243 Ko, il
    reste 46 % de la partition).
  - **Le banc É4 rejoué avec elle** (build `adda3b58`, journal `e4-afe-cost-sr262-run1.txt`),
    part d'un cœur, cœur 0 libre : chaîne en usage 17,9 % (20,1 % avec l'ancienne) ; ancien
    annuleur seul 35,9 % (36,0 %) ; **annuleur « full duplex » seul 23,6 %**, quel que soit le
    niveau de suppression (23,5 à 23,7 %) ; avec le gain 24,9 % ; avec réduction de bruit et
    gain 38,6 % ; « haute performance » 30,4 %. Ses trames font 32 ms au lieu de 16. Sous le
    visage tenu lent : 21,7 % du cœur du visage (32,2 % pour l'ancien), 62,7 % de libre. Mémoire
    interne prise à la création : 13,6 Ko (20,7 Ko pour l'ancien). « Plutôt interne » : 17,9 %
    mais 85 Ko de mémoire interne, hors de question.
  - **Le prix caché : 31 Ko de mémoire interne en moins au repos**, avant toute session
    (106,9 Ko libres contre 137,9 Ko, même banc, même réglage). Lu dans les deux images :
    `.dram0.bss` +24 576 octets, `.iram0.text` +7 264. Par bibliothèque : `libnsnet3.a` 19 048
    octets (les tables d'un réseau de neurones de réduction de bruit), `esp-dl` 10 352, plus
    3,5 Ko ailleurs. **Nous n'utilisons rien de tout cela** : c'est le pipeline tout-en-un
    d'Espressif (« AFE ») qui y fait référence, quoi qu'on lui demande.
  - **Sans ce pipeline, rien de cela n'est lié** : le banc de la nuit dernière (2.6.2, appels
    directs à l'annuleur) ne contient ni réseau de neurones ni `esp-dl` ; les bibliothèques de
    la voix y prennent 3,1 Ko de mémoire interne, contre 10,7 Ko dans le firmware d'aujourd'hui
    (qui porte déjà, par l'AFE de la 2.1.5, 7,6 Ko et 280 Ko de flash de code inutilisé).
- **Lecture d'É5, contre les quatre conditions du propriétaire.**
  - *Par le pipeline tout-en-un* (trois lignes) : simple, oui ; mais il rend 12 points de
    processeur en prenant 31 Ko de mémoire interne, là où la session en duplex n'en a déjà que
    23 de libres. **Il n'apporte pas plus de marge : écarté par la mesure.**
  - *Par appels directs* (l'annuleur, la réduction de bruit et le gain appelés un à un, notre
    propre tampon entre l'alimentation et la lecture) : c'est là qu'est la marge. Attendu, par
    addition de pièces mesurées et **non encore mesuré ensemble** : annuleur à 20 % d'un cœur
    (36 % aujourd'hui), mémoire interne d'une session en duplex vers 39 Ko (23 aujourd'hui),
    alternat un peu mieux qu'aujourd'hui, flash plus petit qu'aujourd'hui. Ce n'est plus
    « trois lignes » : la chaîne de `voice_capture.c` est à réécrire (un fichier et une petite
    partie pure), pour les DEUX modes, puisque garder l'AFE pour l'alternat ramènerait les
    31 Ko. Risque : le son de l'alternat change d'implémentation ; il se revalide à l'oreille
    sur les deux cartes, avec un interrupteur de build pour comparer avant/après.
  - À décider par le propriétaire (point d'étape du 22/12, 21 h) ; rien n'est intégré au dépôt.
- 22/12, 20 h 51 : **le propriétaire : « ok »** à l'étape proposée (écrire la chaîne directe
  dans la copie hors du dépôt et la mesurer au banc silencieux, pour les deux modes).
- 22/12, 20 h 52 – 21 h 12 : **É6, la chaîne directe** (copie de travail, esp-sr 2.6.2).
  - **Les réglages du pipeline d'Espressif, lus dans son code machine** (`afe_init_aec_ns`,
    `webrtc_create`, `webrtc_process`, `afe_fetch_with_delay`, `afe_adjust_gain`, désassemblés
    dans la 2.1.5 et la 2.6.2 : identiques) : par trames de 10 ms, `ns_pro_create(10, 2, 16000)`
    (la suppression la plus forte) puis `esp_agc_open(AGC_MODE_3)` + `set_agc_config(gain 9,
    limiteur 1, cible 3)` (un gain numérique FIXE avec limiteur, pas un gain adaptatif), puis, à
    la sortie, le gain fixe ×10 par produit flottant tronqué et écrêté. Trois fonctions
    documentées (`esp_ns.h`, `esp_agc.h`) : la chaîne directe les appelle avec les mêmes
    arguments.
  - **Le module** : `voice_link/front_end.h` + `port/front_end.c` (copie), deux formes : « mis
    en forme » (alternat : réduction de bruit, gain, gain de sortie) et « annulé » (duplex :
    annuleur « full duplex » économique, gain de sortie). Une trame entre, une trame mono sort.
  - **Banc 1, le coût** (`direct_cost_probe.c`, build `33871340`, journal
    `e6-direct-cost-run1.txt`, carte de l'éditeur de liens gardée) : la carte ne contient **ni
    réseau de neurones, ni `esp-dl`, ni pipeline** ; **mémoire interne libre au repos :
    145,2 Ko** (137,9 Ko pour le même banc avec la bibliothèque d'aujourd'hui par le pipeline,
    106,9 Ko avec la récente par le pipeline). Part d'un cœur, cœur 0 libre : **alternat direct
    16,6 %** (20,1 % aujourd'hui), 0 octet de mémoire interne ; **duplex direct 23,1 %**
    (22,9 % en suppression douce ou la plus forte ; 36,0 % aujourd'hui), 12,7 Ko internes
    (20,7 à 21,6 aujourd'hui) ; « haute performance » 30,0 %. Sous le visage tenu lent : 22,9 %
    du cœur du visage, 62,9 % de libre (ancien annuleur, même banc : 33,1 % et 50,4 %). Pile de
    l'alimentation : 4,4 Ko utilisés sur 12. (Les 20,1 % de la nuit dernière venaient d'un banc
    où rien d'autre ne tournait.)
  - **Banc 2, la comparaison** (build `9bda98f7`, journal `e6-direct-compare-run1.txt`) : le
    pipeline d'Espressif fait comme en session et la chaîne directe, nourris des mêmes trames
    pendant six secondes : **sur 95 744 échantillons, 0 diffère**, sans décalage. L'alternat
    direct sort donc, à l'échantillon près, ce que sort le pipeline.
  - **Ce que cela établit, contre les quatre conditions** : *plus de marge*, oui, mesuré au
    banc (7 Ko de mieux au repos, 9 Ko de moins pour l'annuleur, 13 points de processeur de
    moins en duplex, 3,5 en alternat) ; *sans risque pour l'alternat*, le son est identique par
    construction et par mesure, reste la tuyauterie (le tampon entre l'alimentation et la
    lecture) ; *fonctionnel*, pas encore : aucune session n'a tourné sur cette chaîne ;
    *simple*, un module de 170 lignes et un fichier à rebrancher.
  - L'essai n° 2 (`774ccfb0`) est remis sur l'appareil après chaque banc (21 h 07, 21 h 10).
    Il manque au journal série du banc 1 une ligne de résultat (l'ancien annuleur sur le
    cœur 0) et deux recensements du cœur 0 ; ses chiffres sous le visage y sont.
- 22/12, 21 h 12 – 21 h 30 : **la capture rebranchée sur la chaîne directe, et sa tuyauterie
  vérifiée en silence** (toujours dans la copie). `voice_capture.c` réécrit sur `front_end` :
  l'alimentation lit le convertisseur, passe la trame dans la chaîne, pousse le résultat dans
  un tampon en PSRAM (`VOICE_READY_MS`, 320 ms) que lit le kit ; un lecteur en retard perd les
  trames les plus récentes (comptées), l'alimentation ne l'attend jamais ; plus de tâche à part
  pour créer la chaîne. Le firmware normal ainsi fait pèse 2 844 736 octets, **278 Ko de moins
  que celui d'aujourd'hui**, sans rien de neuronal dans sa carte de liens.
  **Banc de charge** (`APP_T12_LOAD_PROBE` : les médias d'une session, sans salle, haut-parleur
  coupé, quatre phases de 30 s), à comparer aux deux passes du même banc faites avec le
  firmware d'aujourd'hui (`load-probe-175c-run1/2.txt`) :
  - **alternat direct** (`direct-load-half-c3dd55a5`, `direct-load-half-run1.txt`) : autant de
    trames prises et encodées qu'aujourd'hui (1 498 à 1 500 par phase), 0 trame perdue ;
    alimentation 19,2 % du cœur quand la personne parle (23,2 à 24,1 % aujourd'hui), 4,3 à
    4,7 % sur le silence du portillon (5,3 à 6,0 %) ; 836 µs par trame en moyenne, 4,3 ms au plus
    (1 350 à 1 375 µs et 9,3 à 9,8 ms) ; **mémoire interne libre 113,2 à 114,2 Ko contre
    105,6 à 106,6 Ko : 7,6 Ko de mieux** ;
  - **duplex direct** (`direct-load-duplex-30cf6056`, `direct-load-duplex-run1.txt`) : mêmes
    comptes de trames, 0 trame perdue, 0 tick cédé ; alimentation avec l'annuleur 23,5 à 25,9 %
    du cœur du visage (42,5 à 48,3 % dans les sessions du réglage 2), 9,8 à 13,5 ms par trame de
    32 ms, 24,7 ms au plus ; cœur du visage libre à 37 à 50 % ; mémoire interne libre 89,2 à
    92,3 Ko, soit 21 à 25 Ko sous l'alternat direct (l'écart était de 26,4 Ko entre les sessions
    d'aujourd'hui). Référence muette dans ce banc (haut-parleur coupé).
  **Projection pour une vraie session, à confirmer en la jouant** (même écart banc/session que
  l'alternat d'aujourd'hui, 56,5 Ko) : duplex direct vers 36 Ko de mémoire interne libre (22,7
  aujourd'hui), alternat direct vers 57 Ko (49,1). Mon estimation de 21 h (« vers 39 Ko »)
  était un peu haute. Le cœur du réseau, lui, ne change pas (l'annuleur n'y est pas) : c'est
  là que reste le point serré, et remettre l'encodeur à côté des yeux est à essayer en session.
- 22/12, 21 h 30 : **deux firmwares prêts pour l'oreille du propriétaire**, faits dans la copie,
  gardés hors dépôt, **non joués en session** : `bin\direct-duplex-c0974a9f` (duplex sur la
  chaîne directe, relevés toutes les 5 s et journal de conversation) et
  `bin\direct-normal-db64925f` (alternat sur la chaîne directe). L'appareil porte toujours le
  réglage 2 (`774ccfb0`), remis après chaque banc (21 h 27) : aucun des deux n'y est mis sans
  que le propriétaire le sache.
- 22/12, 21 h 37 : **le propriétaire : « fais moi essayer la version cible full duplex ».**
  `direct-duplex-c0974a9f` flashé à 21 h 38 l'appareil au repos, démarrage vérifié (mémoire
  interne libre au repos 95,0 Ko, contre 87,5 Ko avec le réglage 2), capture du journal
  relancée (`direct-duplex-c0974a9f-session1.txt`). Expliqué à sa demande : l'encodeur a été
  mis sur le cœur du réseau parce que l'ancien annuleur ne lui laissait pas de place à côté
  des yeux ; avec le nouveau, le remettre à côté des yeux rendrait une vingtaine de points au
  cœur du réseau (12 à 23 % de libre quand LIA parle) en les prenant au cœur du visage (37 à
  50 % attendus) : à comparer sur ses sessions.
- 22/12, 21 h 41 – 21 h 43 : **première session sur la chaîne directe en duplex, 95 s**
  (`direct-duplex-c0974a9f-session1.txt`), et **le retour du propriétaire : « il comprend mal :
  je demande la météo pour lundi, il parle, je dis non pour mardi et il comprend mal ».**
  - **Les ressources confirment la projection, en mieux pour la mémoire** : mémoire interne
    libre 38,4 à 38,6 Ko, plus gros bloc 23,6 Ko (22,7 Ko et 8,2 Ko avec le réglage 2) ; cœur
    du visage libre 36 à 51 % (22 à 33 %), l'alimentation avec l'annuleur 23 à 31 % (42,5 à
    48,3 %) ; cœur du réseau inchangé, 13 à 20 % de libre quand LIA parle ; 0 image en retard
    hors l'ouverture, aucun plantage, aucun tick cédé.
  - **Défaut 1, la double parole.** Le journal de conversation le montre : des mots de la
    personne apparaissent 5,2 s après le début de la réponse de LIA, un tour est relayé, et
    LIA continue ; elle ne se tait que 5,5 s plus tard, à la deuxième tentative. À la session
    de 20 h 15, avec l'ancien annuleur, les trois coupures avaient pris dans les 0,2 s deux
    fois et 1,7 s une fois. L'annuleur « full duplex » à son niveau de suppression par défaut
    (« aggressive ») abîme donc davantage une voix qui parle par-dessus l'agent. Le banc
    synthétique de la nuit le laissait attendre (voix proche 9 dB plus haute au niveau
    « normal »), je ne l'avais pas pesé en choisissant le défaut.
  - **Défaut 2, de ma tuyauterie.** 51 trames du micro jetées (1,6 s), dont 39 dans une seule
    fenêtre de cinq secondes, pendant un trou d'envoi du réseau (dix « mbedtls_ssl_read error:
    -26752 » en une seconde et demie, Wi-Fi à −79 dBm) : le lecteur n'a plus lu, et mon
    tampon de 320 ms a débordé là où celui du pipeline d'Espressif gardait environ 1,6 s et
    livrait en retard. Une perte que l'essai précédent n'avait pas.
- 22/12, 21 h 44 – 21 h 47 : **variante** : suppression au niveau « normal », le plus doux
  (`VOICE_DUPLEX_AEC_SUPPRESSION 0`), tampon porté à 2 s (`VOICE_READY_MS 2000`), l'annuleur dit
  son mode au début de la session. Build `95d60812` (`bin\direct-duplex-gentle-95d60812`),
  flashé à 21 h 47 l'appareil au repos, démarrage vérifié. Risque connu du niveau doux : il
  laisse plus de reste d'écho (4 dB au banc synthétique), donc LIA pourrait s'entendre.
- 22/12, 21 h 47 – 21 h 51 : **deux sessions sur la variante douce, et deux retours du
  propriétaire : « ca ne va pas du tout et il affiche "dejà en conversation" alors qu'il doit
  arrêter toute conversation en cours si je le lance ! une catastrophe », puis « nouvelle
  session : impossible de l'interrompre ».**
  - **Session 1 (36 s), cassée.** À 22 s, le serveur du fournisseur ferme la liaison
    (« SCTP_ABORT », « Publisher peer connection failed ») ; le SDK se reconnecte (tentative 1
    sur 7), la capture repart, mais plus aucune voix ni transcription pendant quinze secondes.
    Wi-Fi à −83 dBm à ce démarrage. Cause non établie (réseau ou build) ; jamais vu avant.
  - **Session 2 (34 s) : l'interruption ne prend pas.** Les mots de la personne apparaissent
    cinq fois pendant que LIA parle, et sa voix ne cesse pas pendant douze secondes, jusqu'au
    bouton. Aucune trame jetée cette fois (tampon de 2 s).
  - **Verdict d'usage sur l'annuleur « full duplex » de la 2.6.2 : écarté.** Aux deux niveaux
    de suppression essayés, le fournisseur transcrit la personne mais ne la tient pas pour une
    interruption ; avec l'ancien annuleur (réglage 2, 20 h 15) les trois coupures avaient pris
    en 0,2 à 1,7 s. Il coûte un tiers de moins et rend 9 Ko, mais il abîme la double parole,
    qui est tout l'objet du duplex. La « haute performance » (30 %) n'a pas été essayée. **La
    piste 2 perd sa raison d'être pour le duplex ; je l'ai dit au propriétaire à 21 h 57.**
  - **Ce que la soirée laisse d'utile, à proposer à part** : la chaîne directe (sans le
    pipeline tout-en-un) vaut par elle-même — alternat identique à l'échantillon près, 7,6 Ko de
    mémoire interne et 278 Ko de flash rendus, 3,5 points de processeur — et **elle ne demande
    pas la bibliothèque récente** : la 2.1.5 expose les mêmes fonctions (`ns_pro_create`,
    `esp_agc_open`, `aec_create`), son enveloppe `webrtc_*` est identique octet pour octet.
    Avec l'ancien annuleur appelé en direct, le duplex garderait le son du réglage 2.
  - Réglage 2 (`774ccfb0`) remis sur l'appareil à 21 h 53.
- 22/12, 21 h 53 – 22 h 05 : **« Déjà en conversation » : la cause, lue dans les journaux de
  production (lecture seule, codes et durées seulement).** Cinq ouvertures de l'appareil
  refusées (phase « retire ») entre 6 et 23 s après la fin de la session cassée. Après la fin
  d'une session « Live direct », la place du compte reste tenue tant que tourne le **relais**
  (les mots de la session reportés au fil comme un tour de la personne : un tour d'agent
  entier, 12 à 20 s) : `session_end.py` ne rend la place qu'une fois les relais joints. **La
  règle « l'appareil prend la place » codée l'après-midi ne couvre pas ce cas** : elle
  remplace une session tenue en la terminant, or une session déjà en clôture ne peut pas être
  terminée une seconde fois (`begin_closing` refuse une exécution qui n'est plus en cours), et
  l'échec retombe sur le même refus. Lu dans le code, pas encore prouvé par un test. Et la
  règle n'est pas déployée. Les documents écrits l'après-midi (ADR-424, ADR-301, règle de
  zone, guide, FAQ en six langues) promettent donc plus que le code ne fait : à corriger avec
  le code, pas à laisser. Décision de conception à prendre avec le propriétaire (attendre la
  fin du relais côté porte, ou refus distinct et nouvel essai automatique de l'appareil).
- 22/12, 20 h 08 : l'arbre (réglage d'essai à 0) reconstruit après ces deux derniers fichiers :
  build normal **`d9eb3afd`** (`bin\d9eb3afd`), sans avertissement, **jamais flashé** ; il
  remplace `9eb7a803`, dont la copie est retirée. Le dernier firmware normal joué sur
  l'appareil reste `b19dfc53` ; le réglage 3 gardé (`35ad3ce4`) n'a pas le journal de
  conversation.
- 22/12, 22 h 01 – 22 h 40 : **le propriétaire : « option B et je veux un full duplex qui
  fonctionne avec les yeux à 60 FPS, on était pas loin. Allez ! », puis à 22 h 06 : « il est à
  nouveau temps de respirer, reprendre un peu de recul et réfléchir. »** Relecture des mesures
  déjà en main au lieu d'une variante de plus. Session de 20 h 16 : pendant que LIA parle, le
  cœur du visage porte l'annuleur (44 à 47 %) et le visage (22 à 26 % à 30 images par seconde),
  l'autre cœur est à 85 %. À 60 images par seconde le visage prend 37 à 46 % (sessions normales
  de 19 h 10) : avec l'annuleur, 90 à 97 %. Le blocage n'existe qu'à un moment, quand LIA parle :
  le seul où l'annuleur sert, et le seul où la voix redessine les deux yeux à chaque image (93
  yeux par seconde contre 22 à l'écoute, films de l'hôte). Réglages de compilation vérifiés
  (`-O2`, caches au maximum) : rien à y gagner.
- 22/12, 22 h 40 – 22 h 43 : **essai `b35bc44f`** (essai n° 2, visage tenu à 30 images par
  seconde seulement quand il coûte cher). Session du propriétaire (21 s) : trois interruptions
  à la voix effectives ; **ma déduction était trop optimiste** : à côté de l'annuleur le visage
  à 60 images par seconde prend environ 35 % même quand la personne parle, il reste 15 à 22 %,
  et la protection du visage l'a ramené à 30 au bout de dix secondes (« the core 9 % idle ») ;
  un bloc du micro nourri en 41 ms. Conclusion : l'annuleur doit se reposer quand LIA se tait.
- 22/12, 23 h 00 – 23 h 20 : **essai `e70b0c0c`** : l'annuleur ne travaille que sous la voix
  de LIA (drapeau `disable_aec` de la couche d'Espressif, lu dans son code machine : le chemin
  d'une couche faite sans annuleur, l'état gardé). Session du propriétaire (92 s) : 0,2 ms par
  bloc au repos contre 10,4 à 13 ms sous la voix ; cœur du visage libre à 56-58 % à 60 images
  par seconde à l'écoute et quand il parle ; onze tours et quatre consultations. Mais la tenue
  à 30 images par seconde, pilotée par l'état des yeux, est arrivée jusqu'à 1,2 s après le début
  de la voix (cœur à 0 %, un bloc nourri en 48 ms).
- 22/12, 23 h 19 – 23 h 35 : **le propriétaire, à bout** (« il affiche encore DEJA en
  CONVERSATION », « livraison après livraison », puis « je passe en écoute active mais le device
  n'entend rien »). Deux causes, lues en production (lecture seule) et sur l'appareil :
  - **« Déjà en conversation » est côté serveur, deux fois.** (1) Le relais : refus à 23 h 23 et
    23 h 27, 17 à 28 s après une session où il avait parlé. (2) Une session fantôme : à 23 h 19
    le serveur a OUVERT une session dont la réponse s'est perdue sur le Wi-Fi (−82 dBm, dix
    secondes d'attente de l'appareil) ; six refus en 72 s, jusqu'à ce qu'il la ferme depuis la
    page. La production tourne exactement le dernier commit (douze empreintes comparées) : ni la
    règle de l'après-midi ni l'option B n'y sont. Je l'avais écrit en dernière ligne d'un
    message ; il fallait le dire en tête.
  - **L'appareil sourd est ma faute.** À l'arrêt d'une session en duplex, la couche d'Espressif
    se défait dans une tâche à pile interne de 8 Ko ; en session le plus gros bloc libre valait
    8 192 octets : la tâche ne se créait pas, mon code ignorait l'échec, et 31 Ko internes plus
    373 Ko de PSRAM restaient pris (86,4 Ko libres avant une session, 54,9 à 56,3 après, cinq
    relevés). La session suivante ne pouvait plus faire sa chaîne de micro : point vert, aucun
    mot transmis (ses sessions de 23 h 23 et 23 h 24 ; `internal_lowest=12`). Celle de 23 h 26
    a entendu : non expliqué. Le firmware normal a la place pour cette pile, mais portait le
    même échec ignoré.
  - Appareil remis sur le normal validé `b19dfc53` à 23 h 35. Sa décision (23 h 39) : « Pas de
    MEP pour l'instant […] Je veux un device qui fonctionne correctement en full duplex, sans
    bug, fluide et avec un code propre et optimal ». Mon « encore trois heures » lui a valu
    « ENCORE 3 HEURES ?? » : durées d'étapes additionnées, nettoyage compris ; rapporté au
    précédent mesuré du soir (la chaîne directe écrite et mesurée en 44 minutes), une quarantaine
    de minutes jusqu'au banc.
- 22/12, 22 h 45 – 23/12, 0 h 45 : **l'option B, tests d'abord (rien de déployé).** Serveur : un
  démarrage qui rencontre une session en clôture est refusé `session_closing` (409), lu dans la
  phase de la réservation (`reservation_repository.is_closing`,
  `live_binding.live_session_closing`), par la porte (`session_start._retire_and_open`) et par
  le refus propre à la réservation (`binding.refuse_occupied`), pour un navigateur comme pour un
  appareil ; six phrases ; la page (`live-message.ts`, six locales). Rouge vu avant le vert, sur
  PostgreSQL aussi (un lecteur faux fait échouer la preuve). Constat en chemin : sans cela la
  règle de l'après-midi échouait aussi quand la session qu'un appareil venait de fermer avait
  des mots à relayer. Appareil : un refus « occupé » ou « je termine » est redemandé seul, 3 s
  puis toutes les 10 s, quatre fois au plus (cinq ouvertures, sous les six par minute et par
  clé) ; un appui pendant l'attente abandonne ; nouvelle ligne « Je finis la précédente… » en
  six langues. 16 mutants tués sur 16. Amendements (b) d'ADR-424 et d'ADR-301, règle de zone,
  guide, FAQ en six langues, documents techniques : remis d'accord avec le code.
- 22/12, 23 h 43 – 23/12, 0 h 15 : **la chaîne directe dans le dépôt, sur la bibliothèque en
  place, et ses trois preuves silencieuses.** `voice_link/port/front_end.c` (bruit puis gain en
  alternat ; l'annuleur qui laisse interrompre, appelé directement, et seulement sous la voix
  de LIA) ; `voice_capture.c` récrit dessus : ce qu'un démarrage fait, l'arrêt le défait dans la
  tâche qui le demande, sans prendre de mémoire. La tenue à 30 images par seconde suit le même
  fait que l'annuleur (`voice_link_cancelling`, à chaque battement de l'application). Un micro
  qui ne démarre pas termine la session (« Voix indisponible »).
  - **Banc des cycles** (`APP_E7_CAPTURE_CYCLE_PROBE`, builds `f445b75b` et `aca6a5aa`) : cinq
    démarrages et arrêts de suite ; en duplex 106 327 octets internes avant et après chacun des
    cycles 2 à 5, 85 263 au plus bas pendant (21 Ko pris, contre 31 gardés par l'ancienne
    couche) ; alternat : rendu aussi. « THE MEMORY COMES BACK ».
  - **Banc de comparaison** (`APP_E6_FRONT_END_COMPARE_PROBE`, build `ccb49ad9`, bibliothèque
    2.1.5) : 0 échantillon différent sur 95 744, trois fois : l'alternat sur les trames de la
    1.8, l'alternat sur celles de la 1.75C, le micro ouvert avec l'annuleur au travail contre
    l'essai n° 2. Non joué sur une 1.8 elle-même (non branchée).
  - **Banc de charge silencieux** (build `9a6de28d`, sans réseau) : la personne parle :
    0,05 ms par bloc, visage 25,1 % à 60 images par seconde, cœur libre à 72,7 % ; LIA parle :
    nourrissage 42,0 %, visage 21,6 % à 30, libre 36,3 % ; les deux : 43,3 %, 10,1 %, libre
    44,2 % ; aucun retard, aucun bloc perdu ; tenue engagée 0,14 s après le début de la voix.
  - Suite d'hôte entière verte (70 fichiers). Firmware −270 Ko, +6 Ko internes au repos.
  - Appareil remis sur `b19dfc53` après chaque banc. Binaires gardés à 0 h 45 : `final-duplex-
    2a31944e`, `final-normal-ffb90757` (remplacés à 1 h 15 par ceux de la relecture, plus bas).
- 23/12, 0 h 57 – 1 h 13 : **relecture à froid, ligne par ligne, de ce qui a été écrit le soir, et
  ce qu'elle a trouvé.**
  - La bibliothèque de capture ignore le résultat du démarrage de sa source
    (`gmf_audio_src.c` : l'appel n'est pas lu) : un micro qui ne démarre pas laissait donc
    toujours une session ouverte et sourde. Le signalement ajouté la veille (« Voix
    indisponible ») est la seule chose qui le dise ; un démarrage refusé parce que la session
    d'avant n'avait pas pu arrêter son alimentation ne le disait pas : corrigé, et réparé seul
    quand cette alimentation a fini depuis.
  - Des commentaires décrivaient encore l'ancienne couche (trois réglages d'essai qui n'en font
    plus qu'un, une pile de 8 Ko qui n'existe plus) : l'interrupteur vaut 0 ou 1, ses
    constantes mortes sont parties dans le banc qui mesure encore l'ancienne couche.
  - Le niveau du micro se calculait en `double`, que ce processeur n'a pas : en entiers, au
    même résultat exact ; la tâche qui lit la capture passe de 2,2-2,7 % à 1,6-1,9 % de son
    cœur (banc de charge, avant et après).
- 23/12, pendant cette relecture : **l'ouverture « sans réponse » de 23 h 19, expliquée par les
  deux journaux.** LIA ouvre en 1,2 à 1,9 s (toutes les ouvertures du soir) ; celle de 23 h 19 a été
  ouverte en 1 290 ms, mais LIA n'a COMMENCÉ qu'au moment où l'appareil abandonnait, et a
  répondu 1,2 à 1,8 s après. La pile réseau renvoie une demande restée sans accusé au bout de
  1,5 s, puis 3 s, puis 6 s (soit à 1,5, 4,5 et 10,5 s) ; l'appel abandonnait à 10 s, et une
  fermeture ordinaire laisse la pile envoyer ce qu'elle détient encore : le quatrième envoi
  est arrivé, LIA a ouvert une session pour personne. Corrigé sur l'appareil : une ouverture
  attend sa réponse 16 s (`LIA_OPEN_WAIT_MS`, tenu au réglage de la pile par une vérification
  à la compilation). Reste hors de portée ce soir : un cinquième envoi (22,5 s) qui arrive
  après l'abandon, et le même mécanisme pour un tour redemandé (jamais observé) ; le remède
  est une fermeture qui jette ce que la pile détient, qui demande un changement de
  configuration de la pile et un banc dont on coupe le lien.
- 23/12, 1 h 13 – 1 h 29 : **binaires de fin refaits sur ces sources et bancs rejoués**, sans
  avertissement : duplex `final2-duplex-4c6e1464`, normal `final2-normal-5b4aeaca` (remplacés
  à 1 h 47 par les `final3-*`, plus bas). Banc des cycles en duplex (`b44c0a39`, deux passes) : 106 399
  octets internes avant et après chacun des cycles 2 à 5 à la première passe, ± 36 octets à la
  seconde (le réseau connecté vit à côté) ; en alternat (`f6e1a4d2`) : 118 703 avant et après
  chaque cycle, 392 octets pris pendant. Banc de charge (`4152b5da`) : comme les deux
  précédents (libre à 72 % quand la personne parle, à 34,5 % quand les deux parlent ; aucun
  retard, aucun bloc perdu). Démarrages des deux firmwares propres (93 à 95 Ko internes libres
  au repos, 87 avec l'ancienne couche). Suite d'hôte entière verte (70 fichiers). Appareil
  remis sur `b19dfc53` à 1 h 28.
- 23/12, 1 h 30 – 1 h 51 : **un seul firmware pour les deux cartes : la place des deux travaux
  du micro se choisit à la session, plus à la compilation.** Trouvé en relisant ce que ferait
  le firmware duplex sur une 1.8 : le cœur de l'alimentation du micro et celui de l'encodeur
  dépendaient de l'interrupteur d'essai, pas de la carte ; une 1.8 (sans signal du
  haut-parleur, donc en alternat) aurait tourné avec le placement de l'essai, jamais validé
  sur elle. Désormais `voice_capture_keeps_open()` (le choix du build ET une carte qui donne
  le signal du haut-parleur) décide, au moment où les tâches d'une session sont faites :
  micro ouvert → alimentation à côté du visage, encodeur sur l'autre cœur ; alternat → comme
  toujours. Vérifié au banc de charge dans les deux modes (`f1281a2d` : alimentation sur le
  cœur du visage, 42 à 44 % ; `8cfc747a` : alimentation sur l'autre cœur, 22,8 % sur le son
  de la pièce, encodeur à côté du visage), bancs des cycles rejoués (`ba40aefe`, `bff23085` :
  mémoire rendue), suite d'hôte entière verte. **Binaires de fin, sans avertissement :
  `final3-duplex-d12e488c` et `final3-normal-b9b2fad3`** (ils remplacent les `final2-*`),
  démarrés une fois chacun, jamais joués en session. Appareil remis sur `b19dfc53` à 1 h 51.
- 23/12, 2 h 01 – 2 h 15 : **le propriétaire : « installe la version full duplexe que je la
  teste ».** `final3-duplex-d12e488c` installé à 2 h 03, appareil débranché à 2 h 04 (aucun
  journal série). Son verdict à 2 h 15 : **« dernière session encore une session active
  sourde ».** Vu côté LIA (lecture seule) : une session en erreur après 40 s (pas de voix), deux
  qui entendent (96 s et 94 s, 6 et 10 consultations ; l'une ouverte en 14,7 s côté serveur :
  l'attente portée à 16 s l'a sauvée), puis deux sourdes (21 s et 4 s, aucune consultation).
- 23/12, 2 h 16 – 2 h 34 : **la vraie cause des sessions sourdes, et ce n'était pas la mémoire.**
  Aucun plantage enregistré. Le motif (les deux premières sessions complètes d'un démarrage
  entendent, les suivantes non) ne colle à aucune fuite : la veille déjà, une session « qui
  avait entendu sans explication » aurait dû m'arrêter. Lu dans trois bibliothèques :
  - le SDK de la voix ne réinitialise JAMAIS le moteur de rendu qu'on lui prête à la fin
    d'une session ; le haut-parleur reste donc ouvert ;
  - le moteur de rendu ferme puis rouvre son haut-parleur au premier paquet de chaque flux,
    le micro tournant déjà ;
  - la bibliothèque du codec tient les comptes du port que micro et haut-parleur partagent
    (c'est le haut-parleur qui en donne l'horloge) : un haut-parleur fermé pendant que le micro
    tourne est seulement marqué « à couper », la marque survit à sa réouverture, et à l'arrêt
    du micro elle fait couper l'horloge sous un haut-parleur encore compté ouvert. Le micro
    suivant s'ouvre sans horloge : sa première lecture abandonne au bout d'une seconde, son
    alimentation s'arrête, personne n'est prévenu.
  D'où : sourd à partir de la troisième session après un démarrage, sauf quand le premier
  paquet de LIA arrive dans la seconde (il ramène l'horloge). Le firmware normal a le même
  défaut (« une session démarrée mais qui n'écoute pas », 22/12 à 15 h 59). **Reproduit au
  banc, silencieux, à 2 h 34** (banc des cycles refait en banc de sessions, avec le vrai moteur
  de rendu, build `a8346512`) : cycles 1 et 2 à 302 trames, cycle 3 à 0.
- 23/12, 2 h 35 – 2 h 56 : **correction.** Le périphérique du haut-parleur s'ouvre au premier
  paquet d'une session et ne se ferme qu'à sa fin (`voice_speaker.c`) ; toute fin de session
  rend le moteur de rendu et ferme ce périphérique, quel que soit le fil (`voice_media_rest`
  dans `voice_core_ended`), ce qui rend aussi un convertisseur que le moteur gardait à chaque
  flux (1,4 Ko par session) ; un micro auquel le codec ne donne plus rien le dit
  (`voice_capture_failed`) et la session se termine avec « Voix indisponible ». Banc après
  correction : 5 cycles sur 5 entendent, en duplex (`9bcf77d5`) comme en alternat
  (`4d5c13c1`), mémoire rendue ; charge inchangée (`f83c8ae1`). `final4-duplex-465ffd28`
  installé à 2 h 55, `final4-normal-6441c2f1` gardé.
- 23/12, 2 h 57 – 3 h 01 : **son essai, câble branché : trois sessions de suite dans le même
  démarrage (19, 60 et 80 s), la troisième entend.** Son mot à 3 h 01 : « testé, a priori c'est
  ok ». Mémoire interne libre après chacune : 84 983, 84 823, 84 823 octets (92 111 avant la
  première) ; environ 29 Ko libres en session, 17 à 23 Ko au plus bas relevé, 7 796 une fois
  depuis le démarrage. Wi-Fi à −80 dBm : le réseau s'est figé dix secondes pendant la
  troisième (un tour envoyé à LIA en 10 044 ms), 94 blocs du micro (1,5 s) perdus, aucun cœur
  saturé.
- 23/12, 3 h 06 – 3 h 09 : **un micro qui tombe en panne le dit** (banc, build `9762dfc6`) :
  codec d'enregistrement fermé sous l'alimentation en marche → la lecture échoue, la panne
  est lisible, et le cycle suivant entend. Suite d'hôte entière verte sur ces sources.
  Appareil remis sur `final4-duplex-465ffd28` à 3 h 09.
- 23/12, 3 h 24 – 3 h 43 : **la 1.8, sur sa demande (« J'ai branché le 1.8, mets le à jour et
  vérifie le bon fonctionnement »).** Elle portait encore le firmware du 19/12 (`8db2ad00`,
  d'avant le firmware commun) : d'où sa question sur les yeux non centrés (le centrage du
  22/12 est dans le code commun, `eyes_core/src/eyes.c`, le même pour les deux formes
  d'écran). Sauvegarde complète d'abord (16 Mo, 209 s, hors dépôt,
  `1.8-before-update-2026-12-23.bin`, SHA-256 `d5a8c4b5…2339d`). Puis, sur la carte elle-même :
  premier démarrage du firmware commun (« model=1.8 v2 », écran à 60 images par seconde) ;
  banc des sessions (`0490f280`, build de l'essai : « half duplex » à chaque démarrage, cinq
  cycles à 301 trames, panne dite, cycle suivant entendu, mémoire rendue à l'octet) ; banc de
  comparaison (`2bb858fc` : 0 échantillon différent sur 95 744, trois fois) ; banc de charge
  (`f83c8ae1` : alimentation du micro sur le cœur 0, aucun paquet en retard, aucun bloc
  perdu). **`final4-duplex-465ffd28` installé à 3 h 40, le même binaire que sur la 1.75C**
  (l'arbre le redonne à l'empreinte près) : démarrage propre, Wi-Fi à −65 dBm, LIA joignable,
  deux minutes au repos sans une image en retard ni une lecture de capteur manquée. NON
  vérifié sur la 1.8 : une vraie session, les boutons et le toucher (il faut une main).
- 23/12, 3 h 46 – 3 h 52 : **le propriétaire : « il faut passer la version en 0.2.0 ».** Fait
  dans son unique déclaration (`devices/companion/CMakeLists.txt`) et dans les trois valeurs
  d'exemple de la carte d'état ; tests de la carte verts. Binaires 0.2.0 construits sans
  avertissement (`v020-duplex-a9c5d1fd`, `v020-normal-12e9fa8d`, banc
  `v020-bench-sessions-3c916715`). **Aucune carte ne porte encore 0.2.0** : la 1.8 a été
  débranchée avant l'installation (rien n'y a été écrit), la 1.75C n'était pas branchée.
- **Ce qui n'est PAS fait ou PAS prouvé (23/12, 3 h 52)** : le duplex n'a été joué que dans un
  essai de quatre minutes (trois sessions) : son « a priori c'est ok » n'est pas une décision
  d'en faire le fonctionnement par défaut ; les yeux restent à 30 images par seconde sous la
  voix de LIA (60 demande les poses du § 6.F des yeux, à juger au simulateur) ; « Déjà en
  conversation » après une session avec des mots reste côté serveur tant que LIA n'est pas
  déployé (l'appareil redemande seul) ; une session duplex garde 29 Ko de mémoire interne
  libres là où l'alternat en garde 49 (les 20 Ko de l'annuleur, bibliothèque fermée) ; le
  creux de 7,8 Ko relevé une fois n'est PAS dû au duplex (9,9 Ko sur le firmware normal du
  22/12 au même genre d'instant), et la « piste » que j'ai annoncée au propriétaire à 3 h 10
  (envoyer les allocations en mémoire externe) était DÉJÀ en place (seuil à 256 octets, TLS
  externe) : dite sans avoir lu la configuration, retirée à 3 h 15 ; un Wi-Fi faible fait perdre du son du micro quand le réseau
  se fige plus de deux secondes ; la fin « Voix indisponible » n'a été vue qu'au banc ; aucune
  session jouée sur la 1.8 ; le firmware normal d'avant (`b19dfc53`) porte le défaut de la
  troisième session et n'est plus un repli ; l'interrupteur d'essai (`VOICE_FULL_DUPLEX_TRIAL`,
  ses journaux) et les bancs qui lient encore l'ancienne couche (comparaison É6, coût É4,
  sonde T9) restent à retirer ensemble ; la copie de travail hors dépôt (esp-sr 2.6.2) est à
  supprimer.

## 12. Ce que disent les sources, relues le 22/12 après le refus du « non »

- **Espressif** (documentation d'esp-sr, version courante) : un pipeline est fait pour ce cas,
  `AFE_TYPE_FD`, « near-field full duplex », « for a near-field speaker, or for full-duplex calls
  and wake-up with playback » : annuleur « full duplex » (filtre linéaire **et suppression non
  linéaire du résidu**), séparation à deux micros, détecteur de voix neuronal (VADNet), mot
  d'éveil. Les modes « reconnaissance » (linéaires) sont décrits comme servant la reconnaissance
  d'un mot d'éveil, et tous les anciens modes (« reconnaissance », « communication ») seront
  retirés en 3.1 au profit du mode « full duplex ». Trois forces de suppression (« normal »,
  « aggressive », « very aggressive »), la plus douce abîmant le moins la voix proche. Pour un
  volume fort où l'écho reste audible : un réseau de neurones (AECNET), hors de portée d'un S3
  ici (54 % d'un cœur).
- **xiaozhi-esp32** (code lu le 22/12) : ce pipeline est celui qu'il active sur la famille de
  cartes Waveshare à ES7210 et ES8311, la `esp32-s3-touch-amoled-1.75` et sa variante C
  comprises : `AFE_TYPE_FD`, annuleur « full duplex » économique, suppression « very
  aggressive », pas de réduction de bruit ni de gain automatique, VADNet. Son mode de
  conversation « temps réel » (on coupe l'IA à la voix) exige cet annuleur ; il est proposé en
  option sur les cartes qui ont une référence d'écho.
- **Côté serveur** (documentation du cadre d'agents de LiveKit) : la détection d'une
  interruption se règle (mode adaptatif, qui distingue une vraie interruption d'un simple
  acquiescement) et **une fausse interruption se rattrape** : si l'agent a été coupé et
  qu'aucune parole n'arrive, il reprend sa phrase où il s'était arrêté. Avec un modèle « temps
  réel » c'est le modèle qui décide. Ces réglages rattrapent une fausse alerte ; ils n'enlèvent
  pas la voix de LIA du micro (déduction de ma part, non une citation) : l'annulation d'écho
  reste l'affaire de l'appareil.
- **L'annulation d'écho reste à l'appareil, quel que soit le fournisseur** (lu le 22/12 à
  18 h 10, à la question du propriétaire : « avec cette solution encore besoin de faire de la
  place au processeur ? »). Ce n'est plus une déduction :
  - Google, bonnes pratiques de l'API Live (`ai.google.dev/gemini-api/docs/live-api/best-practices`,
    rubrique « Streaming ») : sans annulation d'écho côté client ou matériel (ou un casque), la
    voix du modèle rentre par le micro et est transcrite comme une parole de l'utilisateur,
    « especially during continuous full-duplex sessions (`gemini-live-duplex-1`) ». Leur modèle
    « duplex » lui-même, annoncé le 16/12, le demande.
  - LiveKit, guide du matériel ESP32 (`livekit.com/blog/esp32-custom-hardware-quickstart`), sur
    une carte Waveshare à ES8311 et ES7210 comme la nôtre : la capture passe par
    `esp_capture_new_audio_aec_src` (« ES7210 → AEC → LiveKit »), quatre voies TDM. L'annuleur
    tourne sur la puce dans leur propre exemple.
  - LiveKit, billet « Why you shouldn't build real-time voice agents directly on model APIs » :
    les API de modèles ne font pas l'annulation d'écho ; dans un navigateur ou un téléphone c'est
    WebRTC qui la fait, sans qu'on la voie ; sans elle l'agent s'entend et se coupe lui-même.
  - Non trouvé à cette lecture : une phrase officielle équivalente chez OpenAI et ElevenLabs
    (des sources secondaires disent la même chose ; leurs clients s'appuient eux aussi sur
    l'annuleur du navigateur ou du téléphone).

**Ce que cela change à l'étude :** la façon 2 (interruption à la voix) se fait avec un mode à
suppression du résidu, pas avec le mode linéaire ; l'écart entre la personne et le résidu est la
grandeur à mesurer (É1b) ; une fausse alerte occasionnelle n'est pas rédhibitoire dès lors que le
serveur sait reprendre ; et la levée du verrou des dépendances (§ 4) devient le chemin normal
vers le mode qu'Espressif destine à ce produit, pas une option lointaine.
