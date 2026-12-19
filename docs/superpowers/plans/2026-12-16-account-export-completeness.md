# Export du compte : combler les trous et poser les gardes (16/12)

**Demande du propriétaire (16/12)** : « dashboard/settings?section=security-export est il bien à jour avec
toutes les nouvelles données personnelles ? si ce n'est pas le cas il faudra prévoir d'y ajouter les
gardes nécessaires », puis « oui corriger les trous et faire les gardes » avec sa méthode (lots sans
interruption, TDD, revue adversariale à froid à chaque fin de lot, exécution inline, auto-évaluation
finale). ADR concerné : [ADR-145](../../architecture/ADR-145-Account-Export.md).

## 1. Constat (audit du 16/12, mesuré sur l'arbre de travail)

- **Ce qui tient** : `users/user_data_map.py` et `test_user_data_map_guard.py` obligent chaque table à
  décider purge et export ; 218 tables classées, 130 exportées ; les motifs des tables exclues liées à un
  compte ont été relus un par un.
- **T1 — défaut livré en v6.0.0 (28/11)** : `sms_sending_settings.destination_encrypted` et
  `pending_destination_encrypted` sortent chiffrées (absentes de `_DECRYPTED_COLUMNS`) ;
  `pending_code_digest` (empreinte d'un code à usage unique) n'est pas retirée.
- **T2 — douze colonnes personnelles de `users` absentes de `profile.json`** : le constructeur saute
  toute colonne `SCRUBBED`, classe qui dit « effacée à la suppression du compte ». L'export est déduit
  de l'effacement : téléphone et sa vérification, domicile, dernière position et sa date, photo,
  identité du fournisseur de connexion, portrait du journal (4 colonnes). La docstring du constructeur
  promettait les lieux déchiffrés depuis juillet : jamais codé.
- **T3 — fichiers** : l'archive ne copie que les pièces jointes et les documents des espaces ; l'audio
  gardé des réunions et le contenu des skills écrits par la personne manquent ; rien ne relie une racine
  `PER_ACCOUNT` de `core/storage_roots.py` à l'export.
- **T4 — documentation** : FAQ privacy q11, ADR-145, docstring du constructeur.

## 2. Décisions du propriétaire (16/12, mes trois recommandations acceptées)

1. Les douze colonnes personnelles entrent dans l'archive, déchiffrées par leur porte ; seuls le mot de
   passe haché et la clé d'ingestion restent dehors.
2. L'audio gardé des réunions entre dans l'archive (mesuré : ~13 Mio/h en Opus ; plafond 2 Gio).
3. Les skills écrits par la personne (`provenance = authored`) entrent dans l'archive ; ceux d'un tiers
   (adresse, plugin, bibliothèque, pair) non.

## 3. Lots

| Lot | Contenu | Gardes |
|---|---|---|
| L1 | T1 : colonnes SMS déchiffrées, empreinte retirée | G2 : toute colonne scellée (`*encrypted*`, `*_sealed`) d'une table exportée est déclarée ouverte ou retirée ; contrôle AST des appels `encrypt_data` (le nom qui reçoit la valeur dit qu'elle est scellée, ou il est déclaré) |
| L2 | T2 : décision d'export propre aux colonnes `users`, ouvertures par les portes des domaines | G1 : chaque colonne effacée à la suppression a une décision d'export ; une colonne au nom scellé n'est jamais exportée telle quelle ; toute ouverture déclarée a sa fonction |
| L3 | T3 : registre des racines par compte dans l'export, audio des réunions, skills écrits | G3 : chaque racine `PER_ACCOUNT` est portée (dossier, sélection) ou retenue avec sa raison |
| L4 | T4 : ADR-145 (amendement), index, FAQ six langues, CLAUDE.md, portes finales | — |

## 4. Plan de test

- Unitaire, guards : chaque garde a d'abord un cas qui échoue (l'arbre actuel pour G2 nom et G1, une
  source synthétique pour l'AST, une racine fictive pour G3).
- Unitaire, comportement : `_row_to_dict` sur `sms_sending_settings` ; profil avec ouvertures et
  marqueur `[undecryptable]` ; `StreamingArchive.files` sur des arbres temporaires (sélection, liens
  symboliques jamais suivis, segments d'enregistrement écartés, skills de tiers écartés).
- Intégration PostgreSQL : profil réel avec téléphone, lieux et portrait ; lignes SMS réelles ;
  sélection des skills écrits depuis de vraies lignes ; oracle générique : aucune valeur de l'archive
  n'est un jeton Fernet.

## 5. Journal

(tenu lot par lot, après la revue à froid de chacun)

### L1 — colonnes scellées (fait)

- Tests écrits d'abord (`tests/unit/domains/account_export/test_export_sealed_columns.py`), vus
  rouges : garde par nom sur les deux colonnes SMS ; garde AST sur sept liaisons à un nom sans
  suffixe ; comportement : l'adresse sortait en jeton Fernet.
- Corrigé : `_DECRYPTED_COLUMNS["sms_sending_settings"]` (les deux adresses),
  `pending_code_digest` retirée avec les autres empreintes.
- Les sept liaisons vérifiées une à une et déclarées avec leur destination : `phone_calls.callee_phone`
  (déjà déchiffrée), `media_ai_requests.request_digest`/`config_digest` et
  `routine_webhook_deliveries.body` (tables exclues), le reçu de découverte des Actualités (jeton
  remis à la page), `code_verifier`/`client_secret` (état OAuth dans Redis).
- Limite assumée et écrite dans le test : une valeur rendue par une fonction ou gardée dans une
  variable locale échappe à l'AST ; la garde par nom reste le filet.
- Revue à froid : les jetons internes restés dans des tables exportées (`attachments.io_owner_token`,
  `scheduled_actions.execution_token`, `agent_effects.claim_token`) sont des jetons de verrouillage
  comparés côté serveur, jamais acceptés d'un client : ni secret ni donnée personnelle, laissés.
- Portes : suite unitaire de l'export 106 verts (1 sauté : permissions POSIX sous Windows) ; Black,
  Ruff, MyPy verts.

### L2 — colonnes de `users` (fait)

- Tests écrits d'abord, vus rouges (modules absents) : `tests/unit/domains/users/test_user_column_export_guard.py`
  (décision pour chaque colonne effacée, pas d'entrée périmée, un nom scellé ou secret jamais
  exporté tel quel, une raison partout, seules les deux pièces d'authentification retenues) et
  `tests/unit/domains/account_export/test_profile_export.py` (ouvertures, marqueur, absences).
- Code : `users/user_column_export.py` (la décision, à part de l'effacement) ;
  `account_export/profile.py` (projection ; ouvertures par les portes des domaines :
  `read_home_location`, `location_values`, `telephony/number_state.phone_number_from`, sans cycle
  `users` ↔ `telephony`) ; `builder._fetch_user_profile` la lit, `_row_to_dict` partage le marqueur
  `UNREADABLE` ; docstrings du constructeur et de `SCRUBBED` rendues vraies.
- Intégration PostgreSQL (`tests/integration/domains/account_export/test_account_export_personal_data.py`) :
  profil réel et ligne SMS réelle lus par les portes du constructeur, oracle « aucun jeton Fernet ».
  Écrits après le code, donc rejoués contre deux mutants de l'ancien comportement (greffon pytest
  du scratchpad) : chacun tué par son test, et par lui seul.
- Revue à froid : une colonne déclarée ouverte sans fonction de lecture aurait fait échouer toute
  l'archive (`KeyError`) ; garde ajoutée (les deux ensembles sont égaux). Tests voisins verts :
  isolation SMS (la clé d'ingestion reste retenue) et monde (préférences exportées), 8/8.

### L3 — fichiers des racines par compte (fait)

- Tests écrits d'abord, vus rouges : `test_file_roots.py` (chaque racine `PER_ACCOUNT` décidée,
  cas synthétique d'une racine nouvelle refusée, raisons, dossiers uniques sous `files/`, décisions
  du propriétaire figées) et six cas du flux (`test_archive_stream.py`).
- Code : `account_export/file_roots.py` (le registre : pièces jointes et originaux entiers ;
  enregistrements gardés et skills écrits choisis par leurs lignes ; plugins et archives retenus
  avec leur raison) ; `archive_stream.FileSelection`, `StreamingArchive.files(selections)` (le
  couple écrit en dur disparaît) ; `build_export_archive` lit les sélections et part de leur
  échéance.
- Enregistrements : une réunion prête jusqu'à sa date, une réunion en échec jusqu'à sa suppression
  (une relance en a besoin) ; ni échue, ni en cours, ni purgée, ni d'un autre compte ; l'archive
  expire au plus tard avec le premier enregistrement porté (doctrine des contenus transitoires de
  Focus et Théâtre). Une échéance qui tombe pendant la construction fait refuser la publication
  (`export_content_expired`) : l'export échoue honnêtement et la relance n'emporte plus cet
  enregistrement. Accepté : la fenêtre est la durée d'une construction.
- Intégration PostgreSQL : sélections sur de vraies lignes (six réunions, quatre skills, deux
  comptes) et construction complète avec une vraie tâche : fichiers portés exactement, échéance de
  la tâche égale à celle de l'enregistrement. Trois mutants (toute réunion, tout skill, échéance
  ignorée) tués par leurs tests.
- Revue à froid : deux faiblesses du flux, sans effet sur les sélections actuelles, corrigées avec
  un test vu rouge : une entrée contenant `..` (même résolue dans le compte) aurait donné des noms
  de membres ZIP qui remontent (« zip slip » chez l'outil qui décompresse) ; deux entrées qui se
  recouvrent auraient écrit deux fois le même fichier.
- Portes : export 127 verts (+1 sauté), Black, Ruff, MyPy verts sur les six modules.

### L4 — documentation et portes (fait)

- ADR-145 : amendement du 2026-12-16 (constat mesuré, décision, gardes, rejets) et puce « Archive »
  renvoyée vers lui ; entrée d'ADR_INDEX amendée.
- FAQ privacy q11 réécrite dans les six langues par un script en fichier qui remplace le texte exact
  et vérifie que rien d'autre ne bouge (parité vérifiée) ; le chemin des réglages corrigé au passage
  (« Réglages › Préférences › Sécurité › Export données », l'onglet manquait) ; la page de
  connaissance `docs/knowledge/15_privacy.md` en miroir.
- `CLAUDE.md` : la ligne des racines de stockage dit que l'export porte ou retient chacune avec sa
  raison (budget 158 528 / 160 730) ; `AGENTS.md` régénéré.

### Portes finales

| Porte | Résultat |
|---|---|
| Unitaire : domaines touchés (export, users, SMS, réunions, skills, core) et toutes les gardes transverses | 9 159 verts, 22 sautés ; 6 rouges expliqués : 4 gardes qui lisent l'index git (vertes sur un index temporaire complet, 40/40), `test_audit_scripts_cwd` passager (vert rejoué), comptes dérivés 713 contre 715 métriques (deux métriques neuves d'une autre session, latence d'ouverture du Live : `task release:sync-counts` lui revient) |
| Intégration PostgreSQL | 4 neufs verts ; voisins verts : isolation SMS et monde (8), constructions complètes d'archives des autres domaines (Théâtre, SMS : 8) ; cinq mutants tués |
| `task lint` sur index temporaire complet | backend entier vert (hygiène, sémantique, CC dans le socle, cycles 22/22, Black/Ruff/MyPy sur 5 397 fichiers, documentation, cartes, i18n, observabilité, dépendances) ; arrêt au cliquet de complexité du frontend sur `src/lib/live/session-controller.ts` (CC 16), fichier de la même autre session, que je n'ai pas touché |
| Suite frontend complète | 27 917 verts, 8 rouges dans 3 fichiers, aucun lié à ce chantier (côté web, seul le texte d'une réponse de FAQ a changé, script vérifié) : garde des imports suivis (index git) ; deux du domaine Live en cours dans une autre session, fichiers modifiés entre 19 h 49 et 20 h 03 pendant la suite (libellés `live.error.phone_call_in_progress` absents des six langues ; `hooks/useEndCurrentLiveSession.ts` atteint sans porte de capacité) |
| Garde des marqueurs | 89 543 tests collectés, aucun orphelin |
| Porte documentaire (aperçu) | 0 lien cassé, 0 chemin périmé, 0 orphelin (documents vivants) |

### Relecture après « es-tu satisfait ? » (16/12, soir)

- **Un fichier supprimé pendant la construction faisait échouer toute l'archive** (`FileNotFoundError`
  entre la marche et la lecture ; préexistant pour les pièces jointes, mais j'y avais exposé la racine
  des réunions, que la purge parcourt). Corrigé avec deux tests vus rouges : `_copy` dit « absent »,
  une entrée choisie non tenue est nommée dans `_missing.txt` (calculé après la copie, toutes causes
  confondues), un arbre entier continue sans elle.
- **La garde des colonnes `users` n'avait pas d'issue honnête** : un futur `password_changed_at`
  aurait dû être retenu à tort. Deux règles désormais : un nom scellé ne sort jamais tel quel, un
  nom qui sonne secret est décidé explicitement ; prouvé sur des colonnes fictives.
- **Arbitrage soumis au propriétaire** : l'échéance de l'archive suit le premier enregistrement porté
  (A, en place) ; une conservation courte (1 à 2 h possibles, 0 à 168 h) raccourcit alors l'archive
  ENTIÈRE à quelques minutes. Alternative B : porter l'enregistrement sans raccourcir l'archive (copie
  demandée par la personne, 24 h au plus, privée, purgée avec le compte, comme les pièces jointes
  déjà). Recommandation : B.
- Vérifié sans défaut, par la revue des 121 appels de chiffrement (pas une preuve automatique) : la
  poignée chiffrée de l'accès externe est un jeton remis à l'appareil, jamais stocké ; aucune valeur
  chiffrée ne finit imbriquée dans une colonne JSON d'une table exportée.

### Arbitrage B appliqué (16/12, 21 h 17, « B »)

- Test de bout en bout réécrit d'abord, vu rouge contre A (l'archive expirait à 22 h 18 avec
  l'enregistrement au lieu de 24 h), puis vert : la tâche garde sa fenêtre.
- Code : la notion d'échéance quitte les sélections (`file_roots.Choose` rend un ensemble de
  chemins, `file_selections` une liste) ; le constructeur repart de l'échéance des seules lignes de
  Focus et Théâtre ; garde de typage honnête sur `audio_path`.
- Documentation : amendement ADR-145 (la décision et pourquoi A a été écarté), ADR_INDEX, FAQ six
  langues (« téléchargeable 24 h, enregistrements de réunions compris, même si leur conservation
  s'arrête avant », script vérifié), page de connaissance.
- Portes : export 137 unitaires verts (+1 sauté), 12 intégrations vertes (les quatre de ce
  chantier, flux SMS, parcours SMS croisé, Théâtre), Black, Ruff, MyPy, parité i18n verts.

### Seconde relecture (16/12, 21 h 34, « es-tu maintenant satisfait ? »)

- **Angle mort trouvé** : rien ne relevait les données d'un compte hors de ce que l'archive lit —
  Redis (familles `USER_LEARNING`, « ce que LIA a appris de la personne ») et les tables propres à
  LangGraph. Vérifié famille par famille : aucune ne tient aujourd'hui la seule copie d'une donnée
  de la personne (le registre d'usage des habitudes se reconstruit depuis `product_outcomes`,
  exportée ; les heures de présence sont `user_activity_days`, exportée ; `psyche:state` n'a plus
  d'écrivain, l'état est `psyche_states`, exportée ; le reste est curseur, réglage, cache ou
  tenue de compte). Mais une famille nouvelle y serait restée hors de l'archive en silence.
- **Quatrième garde** (`account_export/other_stores.py`, `test_other_stores.py`, vue rouge puis
  verte) : chaque famille `USER_LEARNING` dit pourquoi l'archive n'en porte rien, chaque autre
  portée Redis par ce qu'elle est, chaque table LangGraph ; une famille nouvelle est refusée tant
  qu'elle n'est pas décidée (prouvé sur une famille fictive).

### Auto-évaluation

- **Générique** : oui. Quatre gardes refusent par construction ce qui a créé les trous : une colonne
  scellée non déclarée (nom et écriture), une colonne de `users` effacée sans décision d'export, une
  racine par compte sans décision, une famille Redis d'apprentissage ou une table LangGraph sans
  décision. Les sélections de fichiers lisent les lignes, jamais une
  convention de noms recopiée.
- **Optimal** : deux requêtes indexées par export (réunions, skills) ; la marche ne parcourt que les
  entrées choisies ; trois déchiffrements de plus au profil ; aucun appel fournisseur, aucun modèle.
- **Fiable** : tests vus rouges avant le code, intégration sur vraie base, cinq mutants tués par
  leurs tests et eux seuls.
- **Robuste** : une valeur illisible est dite, jamais une archive perdue ; un fichier manquant ou
  supprimé pendant la construction est nommé, jamais un export perdu ; aucun lien, `..` ni chemin
  absolu n'est suivi ; l'archive garde sa fenêtre quel que soit l'enregistrement qu'elle porte
  (arbitrage B). Limites assumées et écrites : la garde AST ne suit ni une valeur rendue par une
  fonction ni une variable locale (la garde par nom est le filet) ; l'absence de valeur chiffrée
  imbriquée dans une colonne JSON repose sur la revue des 121 appels, pas sur une garde.
