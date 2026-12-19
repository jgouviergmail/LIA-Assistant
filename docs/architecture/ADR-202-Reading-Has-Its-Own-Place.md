# ADR-202 : ce qui se lit a sa propre destination, ce qui se règle garde la sienne

- **Statut** : accepté
- **Date** : 2026-08-04
- **Portée** : `domains/peers`, `domains/reminders` (nouveau routeur), navigation et hub frontend

## Contexte

LIA produit cinq flux qui s'adressent au lecteur : les messages relayés entre
pairs, les notifications proactives, les notifications d'intérêt, les rappels
en attente et les actions programmées. **Aucun de ces flux n'avait de lieu de
lecture.** Chacun vivait dans le panneau de réglages qui le configure, replié
sous la fréquence, les sources et les interrupteurs qui le gouvernent.

Conséquence mesurée : pour savoir ce que LIA lui avait dit, le lecteur devait
ouvrir les réglages, trouver le bon panneau parmi une trentaine, déplier le bon
bloc — et recommencer cinq fois. Consulter était devenu une opération de
configuration.

Deux flux n'étaient d'ailleurs **pas lisibles du tout** : `peers` n'exposait
aucune route de listage des messages délivrés, et `reminders` n'avait aucune
route de lecture — seulement des écritures.

## Décision

**Une destination de navigation, « Alertes », à droite de « Relations ».** Cinq
sections repliées par défaut, paginées à dix, une par flux. C'est un lieu de
lecture : on y voit ce qui est arrivé, on n'y règle rien.

**Les écrans existants restent les réglages avancés, et leurs liens profonds
restent valides.** Le hub ne remplace rien et ne déplace rien : `?section=…`
continue d'ouvrir le panneau correspondant. Un lecteur qui avait mis un lien en
favori le garde.

**Les deux routes manquantes sont créées en LECTURE SEULE.**
`GET /peers/messages` et `GET /reminders` paginent et comptent, sans exposer
d'écriture. Un domaine qui ne savait qu'écrire ne se met pas à muter depuis un
écran de consultation.

**Le badge d'une section repliée porte son total, et le porte AVANT l'ouverture.**
Un badge sur un bloc fermé existe pour qu'on CHOISISSE quoi ouvrir. Il affichait
`—` jusqu'au dépliage : le seul nombre qui sert à décider d'ouvrir ne
s'obtenait qu'en ouvrant. Les cinq totaux viennent donc d'une **lecture de
comptage unique** au montage (`GET /notifications/hub-counts`), même forme que
la carte des capacités — sondes indépendantes rassemblées par `asyncio.gather`,
**chacune sur sa propre session**, chacune dégradant à 0 plutôt que de vider le
hub. Chaque compte réutilise le repository de la page qu'il décrit : un total
assemblé depuis un autre filtre serait pire que pas de total (ADR-185).

« Une section fermée ne coûte rien » n'a jamais porté sur l'arithmétique mais
sur les LIGNES : un agrégat sur colonne indexée n'est pas une page avec ses
jointures, et la page, elle, attend toujours le dépliage.

**Chaque section publie son total exact à côté de sa page** (ADR-185) : le
compte vient d'un agrégat sur l'ensemble, jamais de la longueur de la page
affichée. `count_delivered_messages` et `count_pending_for_user` existent pour
cela.

**La pagination est un état de section, pas un état de page.** `usePagedSection`
remet la page à 1 quand la section se replie, par ajustement pendant le rendu —
pas dans un `useEffect`, qui aurait ajouté une violation au ratchet
`react-hooks` pour un état purement dérivé.

## Conséquences

**La barre de navigation passe à six destinations.** Elle affiche donc les
icônes seules sous `xl`, les libellés au-delà, et les compteurs de jetons
reculent à `2xl`. Mesuré au navigateur : en allemand à 1280 px, la version
précédente faisait chevaucher « Hilfe » et le sélecteur de mode.

**Le résumé d'une section est visible pliée.** `SettingsDisclosure` reçoit une
`description` optionnelle rendue **à l'intérieur du `<summary>`** : replié ne
doit pas vouloir dire muet.

**Ce qui n'a pas été fait.** Le hub ne notifie pas et ne marque rien comme lu.
Il montre ce qui existe ; l'état « lu » est une notion que le produit n'a pas
et qu'il aurait fallu inventer sur cinq domaines à la fois.

## Alternatives écartées

**Déplacer les cinq blocs hors des réglages.** Cela aurait cassé six liens
profonds documentés et supprimé le lieu où ces flux se règlent, pour un gain
nul : les deux besoins — consulter, configurer — sont réels et distincts.

**Une sixième carte sur le tableau de bord.** Le tableau de bord répond à « que
se passe-t-il aujourd'hui ». Un historique paginé de cinq flux n'est pas une
réponse à cette question.

## Références

- ADR-172 — recherche rapide et liens profonds des réglages
- ADR-185 — un compte affiché est exact, ou il n'existe pas


## Amendement du 2026-12-07 (ADR-406)

Un bandeau sous l'en-tête garde, sur chaque page, ce que la personne n'a pas encore lu ; la page
« Alertes » reste l'historique complet, que le bandeau désigne (« Toutes les alertes »). Le bandeau
ne fait que pointer : lire un avis ne retire rien des alertes.

## Amendement du 2026-12-18 — le chiffre du jour

Demande du propriétaire : chaque section dit aussi combien de ses éléments sont datés du jour.
La même lecture unique le publie (`today` dans `GET /notifications/hub-counts`), et chaque
section le tire de la MÊME instruction que son total : `count(*)` et
`count(*) FILTER (WHERE instant ∈ jour)` sur les lignes de sa page
(`infrastructure/database/day_tally.py`). Les deux chiffres ne peuvent donc pas décrire deux
ensembles (ADR-185).

- **L'instant est celui que la ligne affiche** : la remise d'un message relayé, la création d'une
  notification, d'une proposition ou d'une ouverture de discussion, la réception d'un SMS, la prise
  d'une alerte météo, la sonnerie d'un rappel en attente, la prochaine exécution d'une routine
  armée (activée et active : une routine en pause reste dans le total, jamais dans le jour),
  l'échéance d'un ticket qui « a besoin de moi ».
- **Le jour est celui de la personne** : ses deux minuits, dans son fuseau
  (`core/local_day.local_day_bounds`), jamais ceux du serveur ni d'UTC. Prouvé à Auckland, où
  minuit tombe à 11 h UTC la veille.
- **Le chiffre du jour ne se montre qu'à côté du total avec lequel il a été lu** : jamais pendant
  une recherche, jamais une fois que la lecture propre de la section donne un autre total (une
  suppression depuis). C'est un badge qui ne porte que le nombre, juste devant celui du total
  (demande du propriétaire du même jour, après une première version en pastille « N aujourd'hui »
  sous le sous-titre) : quelques chiffres de large, il laisse au titre sa place sur un téléphone.
  Il porte la couleur du thème EN PLEIN, à côté du total teinté : le vert (`success`) dit un état,
  et c'est la densité, non une teinte de plus, qui distingue les deux nombres dans chacun des cinq
  thèmes (chiffre sur fond plein : au moins 6,0:1 en clair, sombre et OLED, la paire des boutons
  pleins). Un vert essayé d'abord a été écarté pour cette raison (choix du propriétaire).
  Zéro ne se dessine pas : le badge marque un jour où il s'est passé quelque chose, et sa seule
  présence distingue les sections d'un coup d'œil ; un zéro devant chaque section calme noyait
  celles qui avaient quelque chose. Le total, lui, s'affiche à zéro (règle du 2026-08-04). Chaque badge montre son nombre et dit sa
  phrase (« 2 aujourd'hui », « 12 au total ») : un lecteur d'écran l'entend, le survol l'affiche,
  car deux nombres nus côte à côte ne se distingueraient pas (`Disclosure`, `badgeLabel` et
  `leadingBadgeLabel`). La météo officielle, lue en direct chez le fournisseur, n'a ni total ni
  jour.
- **Un jour finit** : la réponse porte `today.ends_at`, le prochain minuit de la personne, et une
  page restée ouverte relit les compteurs trente secondes après (`useHubCounts`) — « aujourd'hui »
  ne montre jamais la veille. Un instant déjà passé, ou plus lointain qu'une journée de 25 h, dit
  une horloge du poste en désaccord avec celle du serveur : jamais une raison de relire en boucle.
