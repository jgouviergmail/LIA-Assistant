# Captures publiques v6.0.0 : liste de prises de vue

**Date :** 2026-11-28
**Statut :** proposée au propriétaire, à valider avant tout tournage.
**Pourquoi :** les captures sont la seule chose que les visiteurs voient de l'application (landing,
README). Revue du propriétaire du 28/11 : beaucoup ne mettent pas en valeur les vrais écrans ni les
fonctionnalités utiles (cartes HTML pauvres ou incorrectes, pas de page Météo, menu « Plus
d'actions » au lieu de « Demander à LIA », analyse des mails absente, pages vides ou mal cadrées).

## Règles de qualité (toutes les prises)

1. **La meilleure page, bien remplie** : l'état le plus parlant de l'écran, avec des données
   fictives réalistes et denses (le monde d'Alex, Morgan, Sam, Studio North, Project Atlas, à Lyon),
   jamais une page à moitié vide.
2. **La fonctionnalité phare visible** sur chaque image, nommée dans sa légende.
3. **Les cartes HTML qui mettent le mieux les données en valeur** : réponses composées du mode
   « HTML + cartes » (phrase d'accroche, sections à icône, tuiles chiffrées teintées, badges,
   frise, lignes, étapes, tableau, encadré final), cartes riches (photo, carte, créneaux).
4. **Réaliste** : images crédibles là où l'écran en montre (Média, lieux), générées pour des
   sujets fictifs, provenance consignée ; aucun dégradé de substitution.
5. **Belle** : cadrage soigné, aucune coupe en milieu de page, le compagnon jamais sur un contenu,
   deux prises en thème sombre pour le montrer.
6. **Vérifiée à l'image** : chaque capture regardée en taille réelle avant publication ; un défaut
   relevé se corrige avant de passer à la suivante.
7. Interface en anglais (comme le README et la galerie), 1440 px de large sur ordinateur, 390 px
   sur téléphone.

## Liste v2 : la matrice des promesses (remplace la première liste)

Chaque prise prouve des fonctionnalités du catalogue public (`landing.features.*`, chapitres de
`chapters-data.ts`) ; entre crochets, ces clés. « Nouveau » : aucune capture n'en montre rien
aujourd'hui. « Refaite » : l'écran existe mais sa capture ne le montre pas bien.

### Chapitre 01, Outils [c8]
| Prise | État | Prouve |
|---|---|---|
| tools-mail-analysis (nouveau) | Analyse de la boîte dépliée au-dessus du courrier | [tools_mail, workbench] analyse ADR-399 |
| tools-mail-ask (refaite, remplace tools-mail-menu) | Message ouvert, liste « Ask LIA » déployée | [workbench] étoiles jaunes, assists |
| tools-mail-assist (refaite) | Réponse proposée à côté du message, coût | [workbench] |
| tools-mail-analysis-classify (nouveau) | Classement corrigé, règle d'expéditeur | [tools_mail] |
| tools-calendar (refaite) | Semaine chargée, « Ask LIA » d'un événement (prépare, enregistre) | [tools_calendar] |
| tools-tasks (refaite) | Toutes les tâches, listes nommées, en retard / aujourd'hui / à venir | [tools_tasks] |
| tools-contacts (refaite) | Fiche avec photo, groupes, derniers échanges | [tools_contacts] |
| tools-files | Document lu dans la page | [tools_files] |
| tools-lights (refaite) | Pièces allumées, couleurs, scènes | [tools_lights] |
| tools-search (nouveau) | Recherche Ctrl+K dans tous les outils | [tools_search] |
| chat-selection (nouveau) | Mots sélectionnés dans une réponse, menu de texte | [text_menus] |

### Chapitre 02, Rédaction et Média [c9]
| Prise | État | Prouve |
|---|---|---|
| writing (refaite) | Document d'une page, proposition en modifications suivies, vues Initiale / Révision / Finale | [writing, writing_proposals] |
| writing-versions (nouveau) | Historique des versions et leurs différences | [writing_versions] |
| media (refaite) | Soirée TV avec de vraies images de programmes | [media_tv] |
| media-cinema (nouveau) | Films à l'affiche, affiches, notes | [media_cinema] |
| media-list (nouveau) | Ma liste et le prochain passage à la télé, alerte | [media_watchlist] |

### Chapitre 03, Agir [c1]
| Prise | État | Prouve |
|---|---|---|
| chat (refaite) | « Prépare ma journée » en HTML riche (frise, tuiles, mails à traiter, encadré) et cartes | [rich_responses, multi_agent] |
| chat-launch-review (refaite, remplace dossier) | Revue de lancement : tuiles teintées, tableau, étapes, sources, calcul exact | [rich_responses, computed_answers] |
| chat-image (nouveau) | Image générée dans la conversation | [image_generation, generated_files] |
| chat-diagram (nouveau) | Schéma Excalidraw dans la conversation | [excalidraw] |
| document (nouveau) | Rapport Word généré, lu dans la page | [document_generation] |
| meetings (refaite) | Compte rendu, décisions, actions, transcription | [meetings] |
| meeting-templates (refaite) | Les trente modèles | [meeting_templates] |
| live (nouveau, si réalisable fidèlement) | Session Live, sous-titres | [live_voice] |
| chat-debug-panel | Étapes, agents, coûts d'une réponse | [multi_agent, natural_language] |
| places, maps, routes (refaites) | Lieu avec photo, lieux sur une carte, itinéraire déplié | [rich_responses] |

### Chapitre 04, Connaître [c2]
| Prise | État | Prouve |
|---|---|---|
| dashboard-wide (refaite) | Accueil entièrement rempli, briefing | [briefing] |
| dashboard-actions | Menu d'une carte de l'accueil | [briefing] |
| memory (refaite, une seule prise) | Mémoire remplie, catégories | [memory] |
| portrait | Comment LIA te perçoit, journaux | [journals, self_knowledge] |
| relations (refaite) | Fiche d'une relation | [personal_crm] |
| sms (nouveau) | Archive SMS | [sms_archive] |
| radio (refaite) | Radio en cours, sources | [personal_radio] |
| psyche, psyche-evolution | Humeur, émotions, évolution | [psyche] |
| avatar-picker | Compagnons | [mood_face, personalities] |

### Chapitre 05, Anticiper [c3]
| Prise | État | Prouve |
|---|---|---|
| workboard, workboard-dossier | Tableau rempli, dossier d'un ticket confié à LIA | [workboard, workboard_delegation] |
| routine-studio | Routine sur condition | [conditional_routines] |
| routine-week (refaite) | Semaine remplie d'exécutions | [reminders_scheduling] |
| notifications (nouveau) | Notifications proactives et discussions ouvertes par LIA | [proactive, proactive_discussions] |
| habits (nouveau) | Carte thermique des 24 heures, séries | [habits, habits_lifecycle] |
| health (nouveau) | Pas et fréquence cardiaque | [health_metrics] |
| weather (refaite : la page) | Page Météo avec alerte officielle | météo ADR-397 |
| weather-alerts (nouveau) | Réglages des alertes météo | météo ADR-397 |

### Chapitre 06, Garder la main [c4]
| Prise | État | Prouve |
|---|---|---|
| approval (refaite) | Brouillon complet à valider | [control] |
| registers (nouveau) | Registres des actions et des consultations | [control, privacy] |
| consumption (refaite) | Consommation et plafonds, cadrage corrigé | [usage_limits] |
| model-routing, administration | Modèles, plafonds | [usage_limits] |
| dashboard-phone (nouveau) | L'application sur téléphone | [native_apps] |

### Chapitre 07, Étendre [c5]
| Prise | État | Prouve |
|---|---|---|
| knowledge-library, knowledge | Espaces, Drive et libellé Gmail | [rag_spaces, mail_label_spaces] |
| skill, skills-library | Compétence interactive, bibliothèque | [skills, interactive_pages] |
| mcp (nouveau) | Galerie de serveurs MCP connus | [mcp, plugins] |

### Chapitre 08, Le cercle [c6]
| Prise | État | Prouve |
|---|---|---|
| peers (nouveau, remplace connections dans ce chapitre) | Mes connexions, partages en lecture, capacités partagées | [peers, peer_shares, peer_capabilities] |
| connections | Connecteurs de services | [workbench] |

### Chapitre 09, S'exercer [c10]
| Prise | État | Prouve |
|---|---|---|
| theatre (refaite) | Répétition en cours avec le coach | [theatre] |
| theatre-review | Bilan du coach | [theatre_coach] |
| language-quarter (refaite) | Conversation et carnet | [language_quarter, language_notebook] |
| focus (refaite) | Séance à plusieurs, même fin | [focus, focus_together] |

### Chapitre 10, Le Monde [c7] et supervision
lia-world, grafana-overview, grafana-costs, grafana-activity : inchangées.

Retirées : memory-library (doublon de memory), journal (texte seul), dossier, tools-mail-menu.
Non montrées faute d'écran propre : devops_cli, browser_control, privacy (au-delà des registres),
peer_safety, peer_provenance, sub_agents (visibles par le panneau de débogage), telephony (carte
d'appel à évaluer en tournage).

## Méthode (revue critique du 28/11, 22 h 50)

La première liste ci-dessus est un point de départ, pas un contrat : elle partait des pages, sans
vérifier ce que chaque écran sait montrer ni garantir la qualité autrement qu'à l'œil. Le
propriétaire demande un travail autonome, exigeant, générique et robuste. D'où :

1. **Couverture par les promesses** : inventaire des fonctions phares que la landing (chapitres),
   le README et les cartes « Comment fonctionne LIA » annoncent ; chaque promesse reçoit au moins
   une capture qui la prouve, chaque capture prouve au moins une promesse. La liste est révisée à
   partir de cette matrice, après lecture des composants de chaque écran retenu.
2. **Prises déclarées** : chaque prise déclare sa route, sa taille, son thème, sa mise en scène et
   les éléments phares qui doivent être visibles ; l'absence de l'un d'eux fait échouer la prise.
3. **Contrôles automatiques à chaque prise** (communs aux campagnes) : page assez remplie (part de
   fond uni bornée), compagnon sans recouvrement d'un contenu, aucun débordement horizontal, aucune
   image cassée, aucune requête imprévue, aucune erreur de console, serveur joignable (une perte
   arrête la campagne avec un message clair au lieu de faux échecs).
4. **Données vraies par construction** : les cartes et les réponses HTML riches sont produites par
   le code du backend (rendus de cartes, normaliseur du vocabulaire de réponse) dans un générateur
   Python vérifié par `--check`, comme `render_native_cards.py` ; un monde fictif unique (Lyon, lundi
   12 octobre 2026) partagé par toutes les campagnes.
5. **Itération** : n'importe quelle prise se refait seule (`--only=` pour toutes), chaque image est
   revue en taille réelle et sa revue consignée (verdict, défauts corrigés).

## Déroulé

1. Outillage : `--only` général, contrôles automatiques, détection de la perte du serveur.
2. Matrice promesses / captures, lecture des écrans, liste révisée.
3. Générateur des réponses HTML et des cartes à partir du backend ; monde fictif partagé.
4. Tournage par groupe, revue en taille réelle, corrections, nouveau tournage.
5. Publication (variantes, galerie, légendes en six langues, README), tests de la galerie.
6. Film de présentation sur ces écrans.
7. Ménage des ressources (demande du 28/11, 22 h 49) : documents de travail, doublons et captures
   périmées déplacés dans `backupv600/` (rien de supprimé), après inventaire de ce qui reste
   référencé (landing, README, docs, film, tests) ; décider pour chaque fichier suivi s'il sort du
   dépôt.
8. Commit, CI, déploiement, démo, release v6.0.0 (tenus jusque-là, décision du 28/11).

## Journal

- 28/11 22 h 50 : méthode arrêtée ; début de l'outillage.
- 29/11 00 h 30 : outillage en place dans les trois campagnes. `shot-quality.ts` mesure chaque
  prise (part d'écran remplie, éléments phares visibles, compagnon sur un contenu ; un fond
  décoratif et le fond d'une boîte de dialogue ne comptent pas) et `placeCompanion` dépose le
  compagnon par un vrai glisser sur la zone libre la plus proche de son coin, en refermant puis
  rouvrant un menu ou une boîte de dialogue ouvert. `shot-specs.ts` déclare cadre, thème, taille du
  compagnon et éléments phares de chaque prise ; `--only` vaut pour toutes ; un mode de calibrage
  mesure sans jamais publier. Session de tournage persistante (`capture-session.ps1`, hors dépôt).
- Réponses composées : `apps/web/e2e/capture/answers/*.html` passent par le normaliseur de
  production dans `render_native_cards.py` (refus si une réparation est nécessaire) ; le catalogue
  réel des 30 modèles de comptes rendus en sort aussi. Fournisseur unifié : Studio North.
- Prises : liste « Ask LIA » ouverte sur les six outils, analyse de la boîte (tableau, classement,
  téléphone), page Météo, page Santé ; Lumières, Contacts, Agenda, Tâches, routines, réunions,
  Concentration à plusieurs, Rédaction et cadrage de la consommation enrichis.
- Défauts de l'application relevés et corrigés : nombres sans séparateur et unité « pas » en dur
  sur la page Santé (et libellés de secours français), types Santé déplacés dans `src/types`.
- CI du commit 28d3bf166 : `TvBroadcastActions.test.tsx` lisait l'horloge réelle (film fixé au
  28/11) ; horloge figée dans le test. Suite complète simulée au 31/12 : aucune autre date absolue.
- En attente de l'accord du propriétaire : générer et télécharger des vignettes réalistes pour la
  page Média (aujourd'hui des dégradés).
- 29/11 : accord donné. 22 images générées sur l'instance de production, la clé restant sur le
  serveur, puis rapatriées ; provenance, prompts et empreintes dans `media-stills/manifest.json`. La
  page Média et la nouvelle prise « cinéma » les montrent ; le monde fictif est rendu cohérent
  d'une campagne à l'autre (en-tête aux 16 destinations, météo identique sur le tableau de bord, la
  page, les alertes, les notifications et la réponse du chat).
- 29/11 : trois campagnes en mode strict, chaque image revue en taille réelle et approuvée par son
  empreinte (`visual-review.json`) : public 15, preuves 12, étendue 44. Défauts corrigés en route :
  voiles détectés selon l'empilement réel, compagnon de l'approbation déplacé hors du panneau, et
  pointeur d'une prise rouverte laissé dans la scène (le déplacement destiné au regard ouvrait
  l'infobulle d'un rendez-vous ; menus non modaux).
- 29/11 : publication (images, variantes WebP, galerie de 58 vues, légendes en six langues, README) ;
  trois preuves périmées sorties du dépôt. Tests de la landing verts (865), parité des langues OK.
- 29/11 : film de présentation porté à 130 s avec la scène de la boîte de réception analysée,
  en-tête v6 dans chaque fenêtre et réponse composée. Trois défauts de l'outillage corrigés :
  l'assemblage joignait les morceaux d'un ancien montage (refusé désormais par nom), la carte des
  temps forts de la landing était réutilisée d'un montage à l'autre (dérivée de l'horloge du film,
  testée), et l'audio des versions de la landing était réencodé depuis l'AAC du master (crête à
  +2,9 dBFS ; pris au mix PCM : −0,8). Livraison prête dans `exports/lia-motion/promo/landing-v6b`.
- 29/11, 10 h 30 : reproche du propriétaire (« pas de théâtre, pas de quartier des langues, pas de
  Rédaction… ») : les cinq espaces de la v6.0.0 n'étaient que des tuiles. Release mise en pause, rien
  déployé. Séquence « Tes espaces à toi » (40 s) ajoutée après la boîte de réception : Rédaction
  (proposition en modifications suivies, « Accepter »), Média (soirée TV avec les images générées,
  « À voir », « Me le rappeler », Cinéma), Théâtre (LIA joue Morgan, bilan écrit), Quartier des
  langues (commande en italien corrigée, mot au carnet), Concentration (minuteur partagé, bilan).
  Musique prolongée sur des raccords mesurés (40 -> 58 à 0,963, 66 -> 58 à 0,992, 66 -> 16 à 0,972) ;
  film de 170 s ; audit de mise en page sans constat sur la séquence.
- 29/11, 12 h 15 : second reproche (« trop rapide, on n'a pas le temps de lire, et illustrer un
  peu »). Chaque espace passe de 8 à 12 s et garde son résultat au moins 2,5 s ; l'ouverture dure
  4 s et laisse lire les cinq noms ; chaque espace a, sous son titre, une image du moment qu'il
  sert (cinq images générées avec la clé de production, gpt-image-2.5-flare, consignes et
  empreintes dans `tools/lia-motion/public/promo/spaces/manifest.json`). Le bilan du Théâtre
  montre « Tes mots » face à la formulation proposée ; les mots barrés et ajoutés de la Rédaction
  ne se touchent plus ; le pointeur se range hors du texte entre deux clics. Musique : pleines
  mesures, groove, pleines mesures, groove, sur les raccords déjà mesurés ; film de 194 s.
  En chemin : les sept composants partagés du film (`src/promo/parts/`) n'avaient jamais été dans
  le dépôt (règle `parts/` du modèle Python, non ancrée) ; règle ancrée, composants versionnés,
  garde `tracked-imports.guard.test.ts`.
- 29/11, 14 h 30 : l'empaquetage refuse deux fois son propre résultat (crête vraie décodée au-dessus
  de −0,5 dBFS : le lecteur README puis les versions AAC 128 kb/s). Le mix s'arrête désormais à
  −2 dBTP, et chaque version est mesurée une fois encodée : au-dessus de −1,0 dBFS, son audio seul
  est réencodé avec l'atténuation nécessaire (−0,8 dB pour les 128 kb/s de cette coupe). Le script
  d'empaquetage entre dans le dépôt (`tools/lia-motion/scripts/package_promo_landing.py`) : les
  règles que la documentation annonçait n'étaient appliquées que par un script de travail.
- 29/11 : ménage. Fichiers de travail, rendus remplacés et anciens résultats de test déplacés dans
  `C:\Users\jgouv\LIA-sauvegardes\backupv600` (registre `MOVED.json`, rien de supprimé). Non
  touchés, à décider par le propriétaire : `.tmp/` à la racine (33 Go, partagé par d'autres
  sessions) et les copies publiées des vues secondaires de la campagne publique
  (`public/screenshots/v2/`, `docs/assets/screenshot-*`), que plus rien n'affiche mais qui restent
  servies à leur adresse publique.
