# Compagnon — énergie et mémoire (19/12/2026)

Chantier ouvert à la demande du propriétaire, le 19/12/2026 vers minuit, après le lot des yeux
vivants ([plan du 18/12](./2026-12-18-companion-living-eyes-plan.md)) :

- faire les optimisations d'énergie qui ne dégradent ni le fonctionnement ni le rendu, pour le
  jour où l'appareil passera sur batterie ;
- traiter la gestion de la mémoire, pour la session LiveKit comme en général ;
- feu vert donné pour toutes les mesures. Il n'y a pas de wattmètre, et l'appareil reste branché.

Architecture qui en résulte : [COMPANION_FIRMWARE.md](../../technical/COMPANION_FIRMWARE.md)
§ 10. Risques ouverts : [COMPANION_QUALITY.md](../../technical/COMPANION_QUALITY.md), R4, R10 et
R27.

## Méthode, sans wattmètre

- L'AXP2101 ne mesure aucun courant : il donne des tensions et une température.
- Deux versions de mesure, chacune avec son fragment de `sdkconfig` hors du dépôt et son propre
  dossier de construction, jamais la configuration en service :
  - `CONFIG_PM_PROFILING` : chaque minute, le temps passé à chaque vitesse et le temps pendant
    lequel chaque verrou a été tenu (Wi-Fi éveillé, port audio, SPI de la dalle, I2C) ;
  - `CONFIG_HEAP_TRACING_STANDALONE` : au relevé « stabilisé », chaque allocation interne
    qu'une session a laissée, avec ses appelants, décodés contre l'ELF archivé.
- Les milliampères viennent de la fiche technique ESP32-S3 v2.2 (tableaux 5-7 et 5-9, sous
  3,3 V à 25 °C). Ce sont des estimations, pas des mesures.
- Chaque ELF flashé est archivé dans le dossier de sauvegardes du poste, sous le préfixe de son
  SHA-256.

## Mémoire

Mesuré sur deux sessions d'agent Fish (LiveKit), lancées par le propriétaire sur la version de
traçage `dcb4c693` :

| | Avant | Point bas de la session | Stabilisé après | Plus grand bloc | Morceaux | PSRAM laissée |
|---|---|---|---|---|---|---|
| Session 1 | 88 295 | 42 975 | 84 843 | 36 864 → 31 744 | 8 → 14 | 406 Ko |
| Session 2 | 84 679 | 42 939 | 84 835 | 31 744, inchangé | 13 → 19 | 1,4 Ko |

(Octets de RAM interne.) Le « plus bas » d'ESP-IDF est la somme des minimums de chaque région,
atteints à des moments différents : c'est un plancher. Seul celui de la fenêtre d'une session se
lit (`heap_caps.c`).

Ce que garde la première session : 3 091 octets en 81 allocations, toutes créées une fois puis
réutilisées. Ce sont les deux blocs de tâches du rendu audio, les files de la chaîne média, le
noyau SRTP, les sémaphores de lwIP par tâche, un bloc TCP dans son attente de deux minutes et le
client HTTP gardé pour LIA. La seconde session garde 654 octets.

Conclusion : il n'y a pas de fuite par session. La première a un coût fixe ; elle coupe le plus
grand bloc libre, qui ne bouge plus ensuite.

Décisions, livrées :

- Le relevé de mémoire est permanent (`sys/memory_census`) : au démarrage, chaque minute, puis
  avant, à la fin et 15 s après chaque session.
- Le seuil de redémarrage au repos est relevé de 48 Ko à 78 088 octets. C'est le besoin mesuré
  d'une session (45 320 octets) au-dessus de la réserve interne (32 768). Il est testé avec les
  valeurs mesurées, et la réserve est vérifiée contre la configuration à la compilation.
- L'ancien commentaire disait qu'une session prenait « environ 14 Ko » : c'était un instantané,
  pas son point bas.

Pas fait :

- Le niveau auquel une ouverture échoue réellement. Il faudrait une version de test qui retienne
  X Ko avant une session, ce qui est facturé et relève du propriétaire.
- La dérive sur de nombreuses sessions, facturée elle aussi.

## Énergie au repos

| | Avant | Après (`8db2ad00`) |
|---|---|---|
| Processeur à 80 MHz | 0 % (240 MHz fixes) | 61 % |
| Radio éveillée | 24 à 38 % (200 à 230 réveils/min, 63 à 114 ms chacun) | 5 à 17 % (≈ 70 réveils/min) |
| Port audio (verrou I2S) | 100 % du démarrage à la première session | 12 ms au démarrage |
| Images en retard, lectures des capteurs en retard | 0 | 0 |

Ordres de grandeur d'après la fiche technique :

- Les deux cœurs en attente consomment 22,0 à 36,1 mA à 80 MHz, contre 32,9 à 47,6 mA à
  240 MHz. Sur 61 % du temps, cela fait environ 6 à 7 mA de moins.
- La radio en réception consomme 88 mA pour la puce entière. Environ 15 points de temps éveillé
  en moins font environ 8 mA de moins. La part éveillée varie avec le trafic du réseau.
- Le port audio ne se chiffre pas d'après la fiche ; le gain est faible.

Décisions, livrées :

1. **Gestion de la vitesse** (`CONFIG_PM_ENABLE`, `sys/power`) : 240 MHz dès qu'un cœur
   travaille, 80 MHz quand les deux sont au repos.
   - Aucun verrou propre : ESP-IDF tient déjà un verrou « pleine vitesse » par cœur, de
     l'interruption qui le réveille jusqu'à sa tâche de repos (`pm_impl.c`). Mes verrous
     « dessin » et « session » ont été mesurés redondants : 40,3 % du temps à 240 MHz avec eux,
     39,0 % sans.
   - 80 MHz plutôt que 40 : c'est la plus basse vitesse tirée de la PLL. Un changement ne touche
     qu'un diviseur. Au quartz de 40 MHz, chaque changement réajusterait aussi le bus de la flash
     et de la PSRAM, caches coupés (`clk_utils.c`), et le tic de 1 kHz en provoque des milliers
     par seconde.
2. **Radio** (`wifi_policy_sleep`, testée sur l'hôte) : elle ne dort jamais pendant une session
   ni pendant une connexion. Connectée et au repos, elle dort entre les balises et se réveille
   pour une sur `NET_REST_LISTEN_BEACONS` = 10 (`WIFI_PS_MAX_MODEM`). Au repos, l'appareil
   n'attend que les réponses à ses propres requêtes, rares : la vérification de LIA une fois par
   démarrage, l'heure toutes les heures. Rien n'écoute.
3. **Port audio** : arrêté dès le codec configuré. La bibliothèque du codec le démarre à chaque
   ouverture et l'arrête à chaque fermeture, comme elle le faisait déjà après chaque session.

Connexions Wi-Fi mesurées, sur 35 démarrages :

| Configuration | Démarrages | Abandons (« no answer », 15 s) | Durée |
|---|---|---|---|
| Versions antérieures | 15 | 0 | 5,8 à 6,1 s, deux fois 11,1 s |
| Vitesse gérée et radio en sieste pendant la connexion | 10 | 4 | 5,9 à 11,3 s |
| Sans vitesse gérée, radio en sieste pendant la connexion | 4 | 0 | 7,2 à 11,7 s |
| Radio éveillée pendant la connexion (règle retenue) | 7 | 0 | 5,9 à 11,8 s |

Les variations de durée existent dans toutes les configurations : elles viennent du réseau. Le
mécanisme des abandons n'est pas expliqué. La règle retenue évite la seule combinaison où ils
apparaissent.

Écartés, avec la raison :

- **Intervalle d'écoute de 3** (celui par défaut) : radio éveillée 34 % du temps au repos, pire
  qu'avant.
- **Veille profonde dès avant la connexion** : 2 abandons sur 3 démarrages.
- **Code du Wi-Fi en IRAM** (`ESP_WIFI_SLP_IRAM_OPT`) : il coûte environ 7 Ko de RAM interne,
  la plus rare.
- **Tic FreeRTOS plus lent** : le dessin cadence ses 60 images par seconde à la milliseconde
  près.
- **Délai d'activité minimal plus court** (`ESP_WIFI_SLP_DEFAULT_MIN_ACTIVE_TIME`) : non essayé.
  Il est gardé en réserve, car il conserve la diffusion du réseau.

## Pas encore fait

- **Une conversation sous ces règles** (R27) : le son, les tours, les outils. Elle est facturée et
  relève du propriétaire. Chaque règle se défait en un seul endroit (R27).
- **Le sommeil léger automatique**, le gain le plus grand : la fiche technique donne 240 µA, plus
  140 µA pour la PSRAM. Plusieurs choses l'empêchent :
  - la liaison USB de la console, qui se couperait ;
  - le dessin à 60 Hz ;
  - la lecture des capteurs à 100 Hz (l'I2C occupe 9 % du temps) ;
  - le tic de 1 kHz.

  Il faut une batterie, et une autre voie pour lire le journal.
- **Le FIFO du capteur de mouvement** (moins de transactions I2C) : utile seulement avec le
  sommeil léger.

## Journal

- 19/12, 00 h – 00 h 30 : les deux sessions du propriétaire sur la version de traçage ; décodage
  des allocations restantes ; relevé de mémoire rendu permanent. La fenêtre de relevé ne s'ouvre
  qu'avec 1 Ko de marge, car ESP-IDF alloue pour l'ouvrir. La version normale `a2d69075` est
  reflashée.
- 00 h 30 – 01 h : relevé de référence, puis version de mesure avec vitesse gérée et verrous
  propres (`040a6ef6`). Les verrous s'avèrent redondants, ils sont retirés. On découvre le port
  audio toujours actif et la radio éveillée 25 à 31 % du temps.
- 01 h – 02 h 15 :
  - port audio arrêté au repos ;
  - veille profonde de la radio (`bab2465e`), avec abandons de connexion ;
  - règle radio testée sur l'hôte, en TDD (`3d95ffdd`) ;
  - variantes : intervalle par défaut (`ac681ff6`), sans vitesse gérée (`9d3b8283`), radio
    éveillée pendant la connexion (`7cba5612`), soit 35 démarrages en tout ;
  - seuil mémoire relevé, en TDD.
- 02 h 15 – 02 h 30 : `CONFIG_PM_ENABLE=y` dans `sdkconfig.defaults`. Le piège : le `sdkconfig`
  généré le 17/12 l'ignorait (`c21558b8`, sans gestion d'énergie, retiré des archives). Il est
  régénéré, et les 46 réglages sont vérifiés présents. La version finale `8db2ad00` est flashée et
  démarre proprement : Wi-Fi au premier essai, LIA en 14 s, aucune image en retard. Suite hôte :
  56 fichiers, 13 142 vérifications, 0 échec.
- 02 h 30 – 02 h 50 : revue à froid du lot, qui corrige trois commentaires.
  - Le commentaire de `wifi_policy_sleep` attribuait les connexions de 6 à 12 s à la sieste
    radio, mais les connexions radio éveillée prennent autant. Seuls les abandons sont établis, et
    leur mécanisme reste inconnu.
  - Celui de `NET_REST_LISTEN_BEACONS` décrivait encore la sieste pendant la connexion.
  - Celui de `memory_census_window_close` omettait le mélange des deux comptes.

  Reconstruit après ces corrections, le binaire ne diffère de `8db2ad00` que par l'empreinte de
  l'ELF qu'il porte et par sa propre empreinte : le code est identique octet pour octet.
  L'appareil exécute donc la source finale. Le `sdkconfig` de la version de traçage, antérieur à
  la gestion d'énergie, est supprimé pour être régénéré.
- 03 h 15 – 03 h 50 : la **garde de configuration**, à la demande du propriétaire (« ce serait
  grave de déployer sans un réglage »).
  - `tools/sdkconfig_guard.py` (12 tests unitaires, écrits avant, RED puis GREEN), appelé par
    `tools/idf.ps1` avant chaque appel à `idf.py`. Il lit les fichiers de valeurs par défaut
    comme ESP-IDF : liste de la commande, puis celle retenue par le dossier, puis
    l'environnement, variante `.esp32s3`, le dernier l'emporte.
  - Si leur contenu a changé depuis la dernière vérification de ce dossier (empreinte
    `sdkconfig.guard` dans le dossier ; la date du `sdkconfig` ne prouve rien, ESP-IDF ne le
    réécrit pas quand rien ne change), il fait d'abord configurer (`idf.py reconfigure`, 21 à
    50 s). Puis chaque réglage doit être tenu tel quel, sinon tout s'arrête avant de compiler
    ou de flasher, avec le nom et la réparation.
  - Les commandes qui ne construisent rien passent toujours (`monitor`, `menuconfig`,
    `fullclean`, la lecture d'un plantage…).
  - Prouvé sur le dossier réel :
    - première construction : configurée puis vérifiée ; la suivante, vérifiée en silence
      (10 s) ;
    - dossier rendu périmé (`CONFIG_PM_ENABLE` « not set ») : `build` et `-p COM8 flash`
      arrêtés, ELF intact ;
    - réparation indiquée (supprimer le `sdkconfig`) : 46 réglages tenus, même code que
      `8db2ad00` ;
    - faute de frappe ajoutée aux valeurs par défaut : `flash` arrêté après la configuration
      (« asked y, absent »), puis retirée : la garde passe ;
    - dossier de mesure : son fragment retenu, retrouvé et vérifié.
  - L'appareil, débranché pendant ces essais, a été rebranché par le propriétaire. Il tourne
    toujours sur `8db2ad00`, aucune image en retard.

## Reprendre

1. Lire une conversation du propriétaire sur `8db2ad00` (R27) : le son, l'ouverture, et
   `late=0`.
2. Avant tout travail sur le sommeil léger : une batterie, et le journal par une autre voie que
   l'USB.
3. Après toute modification de `sdkconfig.defaults` : laisser la garde faire (la première
   commande configure, environ 50 s) et suivre son message s'il s'arrête.
