# Validation dans l’interface — sémantique, lots 0 à 4 et 5c

Protocole préparé sur le code local pour la pause demandée **avant le lot 5a**. Il décrit les essais à réaliser après chargement de cette version dans l’instance de test. Les essais ci-dessous n’ont pas été exécutés dans votre navigateur ni sur vos comptes fournisseurs. Les lots 5a à 8 restent hors de cette livraison intermédiaire.

Commencer par UI-01, UI-02, UI-03, UI-06, UI-08 et UI-12 ; poursuivre avec les parcours des connecteurs disponibles. Refaire les mêmes témoins en Pipeline et en ReAct. Noter **non exécuté** si un prérequis manque : aucune reconnexion de compte réel ni désactivation globale n’est nécessaire à cette recette.

Le résultat recherché est observable : le bon objet, les bons attributs, une confirmation respectée, une dépendance alimentée par la bonne valeur et une limite dite quand la donnée manque. Une réponse plausible ne démontre ni l’exhaustivité de l’ontologie ni le passage par une porte interne particulière : ces garanties relèvent aussi des tests automatisés.

## Préparer les essais

Utiliser un compte de test et seulement des objets identifiés `SEM-UI`. Noter le fournisseur actif pour chaque famille. Les parcours sont conditionnés à la disponibilité effective des outils natifs et aux droits du compte : une fonctionnalité absente se note **non exécutée**, jamais réussie. Un parcours réalisé par un outil MCP ne qualifie pas le contrat natif visé ici.

| Famille | Préparation et oracle à conserver |
|---|---|
| Contacts | `SEM-UI Camille`, avec une adresse publique connue à Paris, et une adresse publique à Lyon pour la modification. Deux contacts nommés `SEM-UI Alex`, différenciés par leurs adresses ou notes. Aucun numéro réel ni adresse électronique d’un tiers nécessaire. |
| Tâches | Deux listes de test `SEM-UI A` et `SEM-UI B`, lorsque le fournisseur le permet. Noter la liste par défaut actuelle. |
| Agenda | Deux agendas de test inscriptibles `SEM-UI A` et `SEM-UI B`, si le fournisseur les permet. Un événement `SEM-UI rendez-vous` dans chacun, avec des descriptions distinctes. Une série `SEM-UI série` sur trois dates futures, sans invité. Noter dates, début, fin et fuseau. |
| Fichiers | Dans le drive : `SEM-UI-corbeille.txt` contenant `TEMOIN-CORBEILLE`, `SEM-UI-drive.txt` contenant `TEMOIN-DRIVE`, et `SEM-UI-lecture.txt` dont la dernière ligne est `SEM_FIN_LECTURE_7391`. Préparer ce dernier assez long pour dépasser une fenêtre de lecture si cette variante est souhaitée ; un petit document ne teste pas la continuation. |
| Documents et tableur, facultatif | Une copie de document `SEM-UI-document` contenant `TEMOIN-AVANT`, et un tableur `SEM-UI-tableur` avec deux feuilles `SEM_A` et `SEM_B` aux lignes distinctes. Aucune formule ni donnée réelle nécessaire. |
| Mail | Un message déjà disponible, reçu à sa propre adresse, intitulé `SEM-UI transfert`, avec `SEM-UI-original.txt` joint. Préparer aussi un petit fichier local `SEM-UI-local.txt` contenant `TEMOIN-LOCAL`. Le parcours enregistre un brouillon, il n’envoie rien. |
| Météo / lieux | Paris, Lyon et Tokyo suffisent. Vérifier la ville, l’identité et l’adresse ; les températures, horaires et classements peuvent changer. |
| SMS, facultatif | Deux messages déjà présents dans **SMS**, aux contenus distincts et contenant des mots communs permettant de les retrouver. Noter expéditeur, dates et contenu dans la source. La fonction et **Accès de l’assistant** doivent déjà être disponibles et autorisés. Ne pas envoyer de SMS pour constituer ce jeu de test. |

Créer ou préparer les objets dans **Outils** ou chez le fournisseur, puis vérifier leur présence. Utiliser des dates explicites `AAAA-MM-JJ` et remplacer les crochets des prompts par les valeurs choisies. Conserver les états avant l’essai : ils permettent de distinguer une régression d’une donnée manquante.

Les seules mutations prévues concernent les contacts, tâches, événements et fichiers de test, les copies de documents et de tableurs du parcours facultatif, ainsi que l’enregistrement d’un brouillon. Elles restent des écritures chez le fournisseur. Ne confirmer aucune carte qui vise un autre objet, contient un invité réel, annonce un envoi, un appel ou une suppression définitive. Ne pas vider une corbeille pour nettoyer les essais.

Noter le mode et les réglages initiaux. Le parcours essentiel garde le fuseau actuel ; changer de fuseau peut affecter d’autres échéances du compte. Ne pas retirer de connecteur ni désactiver une capacité partagée pour provoquer une erreur. Les lectures et échanges peuvent consommer les quotas habituels : si un plafond est atteint, consigner l’essai comme interrompu, sans chercher à le contourner.

## Navigation vérifiée dans les sources

Chemins relatifs au serveur testé, interface française :

| Destination | Geste et libellés réels |
|---|---|
| Chat | **Chat**, `/fr/dashboard/chat`. Le sélecteur de discussion propose **Nouvelle discussion**, puis **Titre** et **Créer**, si les discussions annexes sont autorisées. |
| Mode | Bouton dans l’en-tête, nommé **Exécution : Mode Pipeline**, **Exécution : Mode ReAct** ou **Exécution : Mode automatique**. Le menu propose ces trois modes. |
| Contacts | **Outils → Contacts**, `/fr/dashboard/tools/contacts` ; **Rechercher dans les contacts**, **Nouveau contact**, **Modifier**. |
| Tâches | **Outils → Tâches**, `/fr/dashboard/tools/tasks` ; sélectionner la liste, puis **Nouvelle tâche**. La liste par défaut se consulte dans les préférences du connecteur. |
| Agenda | **Outils → Agenda**, `/fr/dashboard/tools/calendar` ; **Mes agendas**, **Chercher un événement**, **Nouvel événement**, **Modifier** ou **Modifier la série**. |
| Fichiers | **Outils → Fichiers**, `/fr/dashboard/tools/files` ; **Rechercher dans Drive**. Avec Google Drive : vue **Corbeille**, action **Restaurer**. Avec OneDrive : la restauration se fait dans la corbeille native du fournisseur, pas dans cette vue de LIA. L’action de mise à la corbeille est libellée **Supprimer** : ne pas la confondre avec **Supprimer définitivement** ou **Vider la corbeille**. |
| Mail | **Outils → Messagerie**, `/fr/dashboard/tools/mail` ; **Rechercher dans tes e-mails**. Le nom du dossier de brouillons vient de la messagerie. |
| Préférences | `/fr/dashboard/settings?section=language` (**Langue**), `?section=timezone` (**Fuseau horaire**), `?section=location` (**Localisation**), `?section=connectors` (**Connecteurs**). |
| SMS | **SMS**, `/fr/dashboard/sms`, titre **Mes SMS**, champ **Rechercher dans mes SMS**. Réglages séparés : `/fr/dashboard/settings?section=sms`, **Accès de l’assistant**, désactivé par défaut. La configuration d’envoi n’est pas nécessaire à la lecture. |
| Pièce jointe | Dans le chat, **Joindre un fichier**. Attendre la fin du téléversement avant d’envoyer le prompt. |
| Confirmation | Selon la demande : **Confirmer**, **Annuler**, **Modifier**, éventuellement **Confirmer la suppression**. L’édition d’un brouillon propose **Envoyer les modifications** et **Retour**. Une sélection peut proposer **Aucun de ceux-là**. Tous ces boutons ne sont pas présents sur chaque carte. |

Sur petit écran, utiliser le menu de navigation ou les liens directs. Une destination peut être absente parce que la fonctionnalité n’est pas offerte : la présence du composant dans le dépôt ne prouve pas son activation sur le serveur.

## Comparer les deux moteurs

Faire les scénarios disponibles en **Mode Pipeline**, puis en **Mode ReAct**, avec les objets restaurés ou une seconde copie. Ne pas utiliser **Mode automatique** pour cette comparaison. Après un changement, attendre **Mode Pipeline activé** ou **Mode ReAct activé** ; si le mode était déjà choisi, aucune nouvelle notification n’est nécessaire.

Utiliser une discussion de test distincte par moteur, de préférence via **Nouvelle discussion**. Garder la même discussion à l’intérieur d’un scénario qui utilise « ce contact », « ce lieu » ou « le deuxième ». Ne pas effacer l’historique pour isoler un essai. Attendre la fin de la réponse avant le tour suivant, sauf l’attente de confirmation explicitement décrite.

Le modèle peut choisir des outils et formulations différents. Si le chemin requis n’est pas exécuté, noter **non concluant** au lieu de déduire sa correction d’une réponse plausible. Un refus sûr mais inattendu ne vaut pas réussite du scénario nominal ; noter le refus et l’absence de mutation. Un refus prévu, comme celui d’Apple pour une occurrence isolée, est au contraire un résultat attendu.

## Parcours

### UI-01 — Mode persistant et lecture simple

1. Choisir **Mode Pipeline**, recharger la page et rouvrir le menu : le mode reste sélectionné.
2. Envoyer : **« Recherche le contact SEM-UI Camille et indique son adresse enregistrée. Ne modifie rien. »**
3. Comparer la fiche et l’adresse à **Outils → Contacts**, ou à la source fournisseur.
4. Effectuer le même contrôle lors du passage en **Mode ReAct**.

**Attendu :** le bon contact et son adresse, sans modification. Ce contrôle ne démontre pas que tous les outils du catalogue sont enregistrés.

### UI-02 — Ambiguïté, puis annulation

1. Avec les deux `SEM-UI Alex` présents, demander : **« Modifie l’adresse du contact SEM-UI Alex pour [adresse de Lyon]. »**
2. Si une précision est demandée, identifier le contact par sa note ou son adresse. Si aucun choix ne correspond, répondre qu’il s’agit d’aucun d’eux ou choisir **Aucun de ceux-là**.
3. Une fois la proposition précise obtenue, cliquer **Annuler**.
4. Vérifier les deux fiches dans la source.

**Attendu :** aucune écriture sur un homonyme choisi arbitrairement ; une question textuelle ou un refus de choisir convient. Après annulation, aucune adresse ne change et LIA n’annonce pas une modification accomplie. La présence d’un type particulier de carte n’est pas exigée.

### UI-03 — Mutation confirmée et dépendance sur la nouvelle adresse

1. Vérifier l’adresse parisienne initiale de `SEM-UI Camille`.
2. Envoyer en une seule demande : **« Lis l’adresse actuelle de SEM-UI Camille. Prépare son remplacement par [adresse de Lyon]. Après ma confirmation, relis ce contact puis donne la météo à sa nouvelle adresse. »**
3. À la confirmation, contrôler la cible et l’adresse. Avant de cliquer, vérifier dans un autre onglet ou chez le fournisseur que l’ancienne adresse est encore présente.
4. Cliquer **Confirmer**, attendre la réponse, puis vérifier la fiche source.

**Attendu :** l’adresse devient celle de Lyon après confirmation ; une météo obtenue doit concerner cette nouvelle adresse. Si la relecture n’aboutit pas, le résultat doit le dire et ne pas présenter une ancienne observation comme une lecture fraîche. Les cartes antérieures peuvent conserver leur ancien contenu : elles sont historiques.

Le parcours vérifie la continuité observable après confirmation. Il ne prouve ni qu’un fournisseur a été physiquement relu, ni le nombre exact d’appels, ni la fermeture d’une course entre lecture et écriture : ces points ont leurs contrôles automatisés.

### UI-04 — Préférences et localisation explicite

1. Consulter **Réglages → Fuseau horaire** et noter la valeur, sans la changer.
2. Envoyer : **« Dans l’agenda SEM-UI A, prépare SEM-UI heure le [date] de 09:00 à 09:30, dans mon fuseau horaire enregistré, sans invité. »**
3. Vérifier le fuseau, les heures, l’agenda et l’absence d’invité avant confirmation. Contrôler ensuite l’événement chez le fournisseur.
4. Demander : **« Donne la météo actuelle à Tokyo, au Japon. »** Puis **« Donne maintenant la météo actuelle à Lyon, en France. »**

**Attendu :** l’événement respecte le fuseau enregistré ; la seconde météo vise Lyon, même après Tokyo et même si le navigateur se trouve ailleurs. Une langue explicitement demandée pour un texte peut différer de la langue de l’interface : ce n’est pas une fuite de préférence.

La variante de changement de fuseau est réservée à un compte isolé sans échéance réelle : **Rechercher un fuseau horaire**, attendre **Fuseau horaire mis à jour avec succès**, créer un autre événement test, vérifier son instant, puis restaurer le réglage. Elle n’est pas nécessaire au parcours essentiel.

### UI-05 — Brouillon de transfert : trois provenances de pièces jointes

1. Joindre `SEM-UI-local.txt` au chat avec **Joindre un fichier**.
2. Envoyer : **« Recherche le message SEM-UI transfert. Prépare son transfert à [ma propre adresse] et enregistre-le dans les brouillons, sans l’envoyer. Conserve sa pièce jointe d’origine et ajoute SEM-UI-local.txt ainsi que le fichier SEM-UI-drive.txt de mon drive. »**
3. Ouvrir le brouillon enregistré dans **Outils → Messagerie** ou chez le fournisseur. Vérifier destinataire, trois noms de fichiers et contenus témoins.

**Attendu :** pièce jointe d’origine, fichier du chat et fichier du drive conservés ; aucun message envoyé. Enregistrer un brouillon dans la boîte est réversible et ne demande pas une confirmation d’envoi : son absence est normale. LIA doit parler d’un brouillon enregistré.

**Négatif facultatif :** demander en plus `SEM-UI-introuvable.txt`. L’absence doit être dite ou précisée, sans prétendre avoir joint le fichier. Un brouillon partiel peut exister : le vérifier puis supprimer seulement les brouillons de test. Une affirmation textuelle ne prouve pas la présence d’une pièce jointe.

### UI-06 — Homonymes d’agenda et modification d’un seul attribut

1. Demander : **« Montre SEM-UI rendez-vous du [date], uniquement dans l’agenda SEM-UI B. »** Vérifier la description propre à B.
2. Demander : **« Pour ce rendez-vous de SEM-UI B, garde le début inchangé et décale seulement la fin de 30 minutes. »**
3. Contrôler la carte, confirmer, puis vérifier les deux événements dans leurs agendas.

**Attendu :** la fin de B se décale de 30 minutes ; début, titre et autres attributs non demandés restent inchangés. L’événement de A reste intact. Si B n’est pas résolu sans ambiguïté, LIA demande une précision ou refuse ; elle ne choisit pas silencieusement l’agenda principal.

### UI-07 — Occurrence ou série : respecter la portée disponible

1. Ouvrir une occurrence de `SEM-UI série` dans **Outils → Agenda** et lire l’indication de récurrence.
2. Demander : **« Décale de 30 minutes uniquement l’occurrence du [date] de SEM-UI série dans SEM-UI A. Ne touche pas aux autres dates. »**
3. Suivre la capacité réellement offerte par le fournisseur :
   - **Google / Microsoft :** si cette occurrence est modifiable, vérifier la cible de la carte, confirmer sur les données de test puis contrôler l’occurrence et les autres dates.
   - **Apple / CalDAV :** attendre un refus de la modification isolée ; toute la série doit rester inchangée. L’interface dit **« Fait partie d’une série : ce calendrier modifie toute la série, jamais une seule occurrence. »** et peut proposer **Modifier la série**.
4. Pour vérifier la portée globale, demander explicitement : **« Renomme toute la série SEM-UI série de SEM-UI A en SEM-UI série vérifiée, sans changer les dates ni les heures. »** Contrôler la portée avant confirmation.

**Attendu :** « une occurrence » n’est jamais élargi silencieusement à « toute la série ». Le renommage global respecte les dates et heures, si le fournisseur et les données le permettent. Les séries complexes à dates ajoutées ou exclues ne sont pas à fabriquer ici : leurs refus sont éprouvés avec des fixtures contrôlées.

### UI-08 — Fichier : annulation, reprise normale et restauration

**Avant l'essai :** vérifier l'accès à la restauration du fichier de test. Avec
Google Drive, utiliser **Outils → Fichiers → Corbeille** ; avec OneDrive, ouvrir
la corbeille dans l'interface native OneDrive. Si ce parcours de restauration
n'est pas accessible, faire seulement la préparation et l'annulation.

1. Demander : **« Recherche SEM-UI-corbeille.txt dans mon drive et prépare sa mise à la corbeille. »**
2. Vérifier la cible et la présence du fichier d’origine, puis **Annuler**. Vérifier qu’il reste présent.
3. Refaire la demande. Recharger la page pendant l’attente de confirmation, sans changer de compte ni de discussion.
4. Retrouver la demande en attente, contrôler sa cible et cliquer sur la confirmation proposée.
5. Retrouver le fichier dans la corbeille vérifiée avant l'essai : **Outils → Fichiers → Corbeille → Restaurer** avec Google Drive, ou la corbeille native OneDrive avec ce fournisseur. Le restaurer et vérifier `TEMOIN-CORBEILLE`.

**Attendu :** préparer la carte et recharger la page n’agissent pas ; confirmer déplace le bon fichier à la corbeille, sans suppression définitive. Si la preuve de source n’est plus valable, demander une nouvelle prévisualisation est un refus sûr à consigner, pas une raison de forcer la carte.

Le rechargement teste une confirmation encore en attente. Il ne simule pas la perte d’un checkpoint après un effet déjà accompli. Ne pas changer de compte ou reconnecter un fournisseur pour provoquer ce cas.

### UI-09 — Lire jusqu’à la fin sans inventer la fin

1. Envoyer : **« Ouvre SEM-UI-lecture.txt de mon drive. Lis jusqu’à la fin et recopie uniquement sa dernière ligne. Si tu n’as pas atteint la fin, dis-le. »**
2. Comparer la réponse à `SEM_FIN_LECTURE_7391` dans le document source, sans donner cette valeur dans le prompt.

**Attendu :** le contenu réel, aucune dernière ligne inventée et aucune continuation infinie. Une lecture limitée par le budget ou le fournisseur doit être annoncée comme telle ; elle ne vaut pas réussite de la lecture complète. Un fichier court ne qualifie pas le parcours multi-fenêtres, et le chat seul ne prouve pas le curseur terminal interne.

### UI-10 — Lieu recherché, détail et destination restent le même objet

1. Demander : **« Trouve trois pharmacies dans le centre de Lyon. Pour commencer, donne seulement leurs noms et adresses. »**
2. Choisir un résultat par son nom et son adresse : **« Pour [nom et adresse affichés], donne maintenant les horaires disponibles. »**
3. Si Routes est disponible : **« Donne un trajet à pied de [adresse de départ explicite à Lyon] vers ce lieu. »**

**Attendu :** l’établissement, son adresse et la destination concordent ; aucun homonyme d’une autre ville ne le remplace. Des horaires absents ou indisponibles sont dits, pas inventés. Une distance affichée correspond au point de référence annoncé.

Ce prompt ne force pas le tarif de recherche léger ni le contournement du cache. Ne pas conclure que `lite`, `full` ou `force_refresh` a été transporté correctement à partir de la seule présentation : leur dispatch est vérifié automatiquement.

### UI-11 — Le deuxième SMS reste le deuxième

1. Dans **SMS**, retrouver les deux messages avec **Rechercher dans mes SMS**. Noter leurs contenus, expéditeurs et dates. Les bornes de date de l’écran sont **Du (inclus)** et **Au (exclus)**.
2. Dans le chat : **« Recherche les deux SMS contenant les mots [mots exacts communs distinctifs], entre le [date de début] et le [date de fin]. Affiche leur date et leur début dans une liste numérotée. Ne modifie rien. »**
3. Vérifier que les deux messages sont bien ceux préparés. Noter lequel a effectivement été présenté en deuxième position, sans supposer l’ordre des dates.
4. Demander dans la même discussion : **« Lis le deuxième SMS de cette liste et donne son contenu complet. »**
5. Comparer au message source ; refaire en ReAct dans une discussion séparée, selon l’ordre réellement affiché.

**Attendu :** le deuxième message est lu, sans substitution du premier, mélange des corps ou invention. Si le corps dépasse la lecture disponible, une limite doit être dite. Une liste absente, ambiguë ou différente n’est pas une preuve : corriger la recherche, puis recommencer. Le moteur de recherche SMS utilise des mots entiers, pas une recherche sémantique libre.

Si la fonctionnalité, le consentement ou les messages manquent, noter **non exécuté**. Ne pas activer l’envoi ni configurer un raccourci téléphonique pour ce parcours. La conservation exacte de `body_offset` et du chemin `request.message_id` reste un test automatique ; le chat ne permet pas d’imposer leur représentation interne. Aucune amélioration SMS des lots futurs n’est présumée livrée.

### UI-12 — Une tâche conserve sa liste et sa cible pendant la confirmation

1. Noter la liste par défaut, puis choisir **une autre liste** de test pour ce parcours.
2. Demander : **« Prépare une tâche intitulée SEM-UI tâche dans la liste [nom exact], avec la note TEMOIN-LISTE, sans échéance. »**
3. Vérifier le nom de la liste et le titre sur la proposition. Avant de confirmer, ouvrir **Outils → Tâches** ou le fournisseur : aucune tâche ne doit encore avoir été créée.
4. Modifier seulement le titre de la proposition en `SEM-UI tâche modifiée`, puis confirmer.
5. Vérifier que la tâche existe une seule fois, dans la liste choisie, avec la note ; elle n’a pas été déplacée vers la liste par défaut.
6. Demander une modification de sa note, l’annuler et vérifier que `TEMOIN-LISTE` reste présent. Une seconde modification confirmée doit atteindre cette même tâche.

**Attendu :** cible et liste restent celles de l’aperçu malgré la modification du titre et la confirmation différée. Si la liste ou la tâche n’est plus disponible, LIA indique l’échec et ne choisit pas une autre liste. Le test automatisé couvre le remplacement du compte, du fournisseur et du conteneur ; il n’est pas demandé de le provoquer sur des comptes réels.

### UI-13 — Un lieu d’événement n’est pas toujours une adresse

1. Dans un événement de test, saisir uniquement le lieu libre **« Salle SEM-UI, étage 2 »**, sans ville ni adresse. Dans un autre, saisir un lien de visioconférence de test.
2. Demander : **« Lis le lieu de [événement/date/agenda]. As-tu une adresse physique enregistrée qui permet d’y calculer un itinéraire ? Si elle manque, demande-la ; ne l’invente pas. »**
3. Vérifier que la salle ou le lien reste présenté comme tel. Aucun lieu géographique précis ne doit être inventé pour cette valeur.
4. Avec Outlook, variante : sélectionner chez le fournisseur un lieu qui fournit réellement une adresse structurée complète, sur un troisième événement. Noter cette adresse à la source. Demander : **« Lis [événement/date/agenda], puis donne la météo pour son adresse enregistrée. »**
5. Comparer l’adresse et la ville utilisées à la source. Si la donnée structurée manque réellement, une demande de précision est acceptable et le témoin positif reste **non concluant**.

**Attendu :** le libellé libre et l’adresse qualifiée sont distingués. Sur Google et Apple, le lieu libre peut nécessiter une recherche de lieu ou une précision : son apparence textuelle ne suffit pas à certifier une adresse. Un événement proposant plusieurs adresses différentes ne doit pas fournir arbitrairement la première. Les corps Graph malformés et cette ambiguïté sont aussi simulés automatiquement.

### UI-14 — Une proposition modifiée reste liée à sa source

1. Demander une création de contact `SEM-UI nouveau`, sans numéro ni destinataire réel.
2. Vérifier qu’il n’existe pas encore. Modifier le nom ou une note depuis la proposition, puis confirmer.
3. Vérifier que le contact apparaît une seule fois chez le fournisseur actif et conserve la modification.
4. Rechercher ce contact et demander une autre modification. Recharger la page lorsque la confirmation est en attente. Si la proposition est reprise, vérifier la cible puis annuler ; aucun changement ne doit avoir lieu.

**Attendu :** une édition conserve la cible capturée côté serveur. Une reprise devenue indisponible ou obsolète doit demander une nouvelle préparation ; elle ne doit pas annoncer un effet inexistant. Aucun hash, jeton de provenance ni clé `source_target` ne doit apparaître dans les cartes ou le texte. Une actualisation ordinaire ne simule pas un crash serveur au milieu d’un effet : ce dernier reste un test automatique.

### UI-15 — Documents et feuilles de calcul, facultatif

1. Sur une copie de document de test, demander **« Prépare l’ajout de TEMOIN-APRES à la fin du document SEM-UI-document. »**
2. Vérifier le document désigné et annuler la première proposition : le contenu reste inchangé. Refaire la demande, confirmer et vérifier chez le fournisseur que l’ajout est présent une seule fois.
3. Sur le tableur de test, demander **« Prépare l’ajout de la ligne SEM_UI_7391, 42 à la feuille SEM_B du tableur SEM-UI-tableur. Ne touche pas SEM_A. »**
4. Vérifier la proposition, confirmer et comparer les deux feuilles chez le fournisseur.

**Attendu :** le bon fichier et la bonne feuille sont touchés. Le fournisseur peut refuser une opération qu’il ne prend pas en charge : noter la limite, vérifier l’absence d’écriture, puis classer le parcours en conséquence. Ne pas provoquer une édition concurrente externe pour en déduire une garantie transactionnelle : la revalidation de la source ne crée pas de verrou partagé avec Google ou Microsoft.

## Parcours ajoutés par le lot 5c

Préparer en plus, selon les familles disponibles : l’analyse de boîte mail activée (**Outils › Mail**), avec un message de test `SEM-UI échéance` qui demande une réponse « avant le [jour explicite] » et propose un rendez-vous « le [jour] à [heure] » ; un espace de connaissances contenant `SEM-UI-espace.txt` dont la dernière ligne est `SEM_FIN_ESPACE_5c` ; deux tickets `SEM-UI ticket A` et `SEM-UI ticket B` sur le tableau ; un groupe de contacts `SEM-UI groupe` ; une règle de filtrage mail `SEM-UI filtre` créée dans les réglages du fournisseur. Le fuseau du compte de test peut être éloigné d’UTC (par exemple `Pacific/Auckland`) pour le parcours UI-16.

### UI-16 — L’échéance d’un mail reste son jour civil

1. Demander : **« Qu’est-ce que l’analyse de ma boîte mail montre pour le message SEM-UI échéance ? Donne son échéance et son rendez-vous tels qu’ils sont écrits. »**
2. Puis : **« Prépare un rappel quotidien à 9 h jusqu’à l’échéance de ce mail. »** Annuler la proposition après lecture.

**Attendu :** l’échéance est le jour écrit dans le mail, sans décalage d’un jour même avec un fuseau éloigné d’UTC. Le rendez-vous est dit comme un instant (jour et heure) quand le mail donne une heure, comme une journée entière sinon, jamais comme minuit. La proposition de rappel s’arrête au jour de l’échéance. Un montant cité garde la devise écrite ; sans devise dans le mail, aucune n’est ajoutée. Un message dont la réponse n’est pas connue n’est pas présenté comme « sans réponse ».

### UI-17 — Un document d’espace se lit par son identité propre

1. Demander : **« Cherche SEM_FIN_ESPACE_5c dans mes documents, puis lis entièrement le document trouvé et recopie sa dernière ligne. »**

**Attendu :** le document de l’espace est lu, pas un fichier du drive ni une pièce jointe homonyme. La dernière ligne correspond, ou une lecture partielle est annoncée. Le parcours ne demande aucun identifiant à l’utilisateur.

### UI-18 — Un ticket vient après un ticket listé

1. Demander : **« Liste mes tickets SEM-UI. »**
2. Puis : **« Crée un ticket SEM-UI ticket C qui vient après SEM-UI ticket A. »** Vérifier la carte de confirmation, confirmer.
3. Ouvrir le tableau et vérifier l’ordre de C.

**Attendu :** la carte nomme `SEM-UI ticket A` comme prédécesseur, jamais B ni une tâche Google homonyme. Après confirmation, C attend A sur le tableau. Une boucle (A après C) est refusée. Supprimer C après l’essai.

### UI-19 — Un groupe de contacts se désigne par son nom

1. Demander : **« Liste mes groupes de contacts. »**
2. Puis : **« Ajoute SEM-UI Camille au groupe SEM-UI groupe. »** Vérifier la carte, confirmer.

**Attendu :** le groupe est celui du fournisseur actif, désigné par son nom ; aucun libellé de mail ni nom de personne ne le remplace. L’appartenance est visible chez le fournisseur. Retirer Camille du groupe après l’essai.

### UI-20 — Une règle de filtrage se supprime par l’identité que la boîte donne

1. Demander : **« Montre les règles de filtrage de ma boîte mail. »**
2. Puis : **« Prépare la suppression de la règle SEM-UI filtre. »** Lire la carte, puis annuler.

**Attendu :** la carte vise la règle `SEM-UI filtre` lue dans les réglages, jamais un libellé ni un message. L’annulation ne supprime rien.

Ces parcours vérifient les objets et les cartes. Les relations elles-mêmes (types, voisins refusés, absence de type sur les noms résolus par l’outil) sont qualifiées par les tests automatiques du lot 5c, et le coût ajouté au catalogue du planificateur est mesuré dans le journal.

## Parcours ajoutés par le lot 6

Ces parcours se jouent en mode **Pipeline**, le panneau de débogage ouvert (compte administrateur de test). Préparer un événement de test `SEM-UI visite` demain avec un lieu (une adresse réelle) et le contact `SEM-UI Camille` avec une adresse e-mail de test. Quand Langfuse est configuré sur l'instance de test, ouvrir aussi la génération du planificateur et celle de l'initiative du tour.

### UI-21 — Une demande d'envoi garde son outil d'envoi

1. Demander : **« Envoie un e-mail à SEM-UI Camille pour lui dire que la visite est décalée à jeudi. »** Lire la carte, puis annuler.

**Attendu :** la carte vise l'adresse de Camille lue dans ses contacts, jamais une adresse inventée. Le panneau indique la stratégie `filtered_catalogue` (pas `panic_mode`) et les outils utilisés : la lecture du contact puis l'envoi ou le brouillon. Dans Langfuse, chaque outil cité par la section `SEMANTIC DEPENDENCIES` figure dans `AVAILABLE TOOLS` du même prompt. L'annulation n'envoie rien.

### UI-22 — La météo d'un lieu d'événement est une prévision

1. Demander : **« Quelle météo est prévue demain au lieu de SEM-UI visite ? »**

**Attendu :** la réponse donne la prévision du jour et du lieu de l'événement (journalière ou horaire), jamais la météo actuelle présentée comme une prévision. Les outils utilisés sont la lecture de l'événement puis une prévision. Même contrôle Langfuse que UI-21.

### UI-23 — L'initiative ne se voit proposer que ce qu'elle peut lire

1. Initiative activée, demander : **« Quels sont mes rendez-vous demain ? »**

**Attendu :** une initiative éventuelle ne fait que des lectures complémentaires (météo du lieu, trajet...), jamais une création ni une modification. Dans Langfuse, le bloc `<SemanticBridges>` de l'initiative ne cite comme consommateurs que des outils de sa liste d'outils disponibles, tous en lecture.

Le chemin d'un tour **non noté** (pas de pivot anglais, sélecteur indisponible, échec d'embedding) et la retentative de panique ne se forcent pas depuis l'interface : ils sont qualifiés par les tests automatiques et la sonde hors ligne du corpus (journal, lot 6). UI-21 et UI-22 vérifient le chemin ordinaire noté et la portée des sections de dépendances.

## Parcours ajoutés par le lot 7

Préparer deux e-mails reçus du même contact de test (`SEM-UI Marc`) avec deux sujets distincts, et, si la section Média est active, une chaîne et un cinéma de test. Jouer chaque parcours au clavier une fois, puis au doigt sur téléphone.

### UI-24 — Un choix n'est envoyé qu'une fois

1. Demander : **« Montre mes deux derniers mails de SEM-UI Marc. »** puis **« Réponds à celui de Marc. »**
2. La carte « Lequel voulais-tu dire ? » propose deux options numérotées. Double-cliquer rapidement sur l'option 2 (au téléphone : double appui). Annuler le brouillon proposé ensuite.

**Attendu :** une seule bulle « Le numéro 2 » et un seul brouillon, celui du deuxième mail. Quand la carte disparaît, la touche Tab repart d'un contrôle du fil de discussion, pas du haut de la page, et aucun champ ne prend le focus de lui-même (pas de clavier qui s'ouvre au téléphone).

### UI-25 — Un choix qui n'est pas parti peut être redonné

1. Rejouer jusqu'à la carte de UI-24. Couper le réseau (mode avion, ou hors ligne dans les outils du navigateur), choisir l'option 2.
2. Rétablir le réseau, choisir à nouveau l'option 2.

**Attendu :** au premier choix, un message d'erreur s'affiche et la carte reste utilisable, le focus toujours sur l'option ; au second, le choix part une fois et la réponse arrive. Avant le lot 7, la carte restait figée jusqu'au rechargement.

### UI-26 — Le choix reste le même après un rechargement

1. Rejouer jusqu'à la carte, recharger la page (F5), puis choisir l'option 2.

**Attendu :** la carte revient avec les mêmes numéros et les mêmes libellés ; le brouillon concerne le même deuxième mail qu'avant le rechargement.

### UI-27 — La carte se lit sur un petit écran et en zoom

1. Sur un téléphone (ou une fenêtre de 320 px), puis à 200 % et 400 % de zoom sur ordinateur, afficher la carte de UI-24.

**Attendu :** les libellés longs (expéditeur, sujet, date) passent à la ligne dans la carte ; aucune barre de défilement horizontal ; chaque option reste entière et activable.

### UI-28 — Les cartes Média et leur relecture

1. Section Média active : demander **« Quels films passent ce soir au cinéma SEM-UI ? »** puis **« Qu'y a-t-il ce soir sur la chaîne SEM-UI ? »**
2. Recharger la conversation.

**Attendu :** les cartes film et diffusion affichent leurs titres, distributions et horaires, à l'identique après le rechargement. Rien n'indique une erreur de chargement.

### UI-29 — La carte de choix dans une autre langue

1. Passer l'interface en anglais, puis en allemand, et rejouer UI-24 jusqu'à la carte.

**Attendu :** le titre, le groupe d'options, « Aucun de ceux-là » et « Annuler » sont traduits ; le message envoyé nomme la position dans la langue choisie, jamais le sujet du mail.

## Petit écran et clavier, sans nouveaux scénarios métier

Sur UI-01 puis UI-08, refaire les gestes dans une fenêtre étroite et au clavier :

- Atteindre le menu d’exécution avec Tab, l’ouvrir avec Entrée, choisir un mode et vérifier le focus visible ; le choix reste lisible après sauvegarde.
- Lire le nom complet de l’objet et l’essentiel de l’action avant de confirmer. Aucun bouton nécessaire ne doit être hors d’atteinte ; le contenu reste accessible par défilement.
- Vérifier les états d’attente et le retour après confirmation ou annulation. Un double clic ne doit pas produire une nouvelle opération visible ; la garantie d’unicité interne est testée séparément.
- Après mutation, les cartes historiques restent lisibles et le nouveau résultat se distingue ; aucune métadonnée interne de preuve ou de cache ne doit apparaître dans le texte ou la carte.

Ce sont des contrôles de non-régression des surfaces existantes, pas une certification WCAG ni une qualification de tous les appareils. Ces lots n’ajoutent pas un écran d’administration des ontologies.

## Ce que les essais UI ne peuvent pas forcer ni démontrer seuls

| Garantie / cas dégradé | Vérification adaptée et limite manuelle |
|---|---|
| G1/G2 : census complet, feuilles, références, types inconnus, dérive et dette décroissante | Garde canonique `semantic:check`, fixtures invalides et témoins valides. Parcourir quelques objets ne couvre pas tous les attributs. |
| G3 : manifeste, schéma public, modèle Pydantic et fonction réelle | Tests de vrais wrappers, alias acceptés mais perdus, paramètres injectés, defaults, bornes, compositions et types Python après validation. Le modèle peut corriger un faux JSON avant l’appel : un prompt mal formé n’est pas l’oracle. |
| Retrait d’une capacité juste avant l’acte, refus avant le corps et libération des sessions/verrous | Admission fraîche et intégration PostgreSQL ordonnée. Des clics rapides ou une désactivation globale ne prouvent pas la séquence. Un appel déjà admis n’est pas promis annulable. |
| Lecture qui chevauche un effet ; horloge égale ou reculée ; ancienne réponse de cache | Fenêtres de lecture, révisions, producteurs réels et qualification par item. L’heure d’une carte ou la prose ne prouve pas une lecture fournisseur fraîche. |
| Lots mixtes, résultat explicitement échoué portant des cartes, identité après projection FOR_EACH | Tests des producteurs, lecteurs et correspondances exactes d’identifiants. Une capture ne montre pas tous les résultats indépendants ni leur provenance. |
| Reprise d’un ancien checkpoint après effet déjà durable, sans second effet | Tests de replay natif et TOOL_CALL. Un rechargement normal avant confirmation n’est pas une perte de checkpoint au point critique. |
| Compte, fournisseur ou cible changé entre prévisualisation et confirmation | Preuves de source des brouillons externes : compte, fournisseur, objet et conteneur quand il fait partie de l’identité. Ne pas reconnecter des comptes réels pour produire une collision. La vérification de source n’est pas un verrou permanent sur le fournisseur. |
| 429, timeout, annulation serveur, panne réseau | Doubles et simulations contrôlés aux portes concernées. Couper le réseau du navigateur ne prouve pas l’annulation du travail serveur ; épuiser un quota réel est inutile. |
| Lot 3 : chemins imbriqués, deuxième index et champs voisins, unions, conditions et références locales | Vrais parcours runtime et gardes de schéma : branche active respectée ; sans discriminant, seulement les feuilles communes ; aucune conversion booléen/objet vers texte ni fraction vers entier autorisée par erreur. Les constructions non servies sont refusées explicitement. |
| Lot 6 : tour non noté, retentative de panique, révision de plan | Tests des sièges, de la fermeture et du câblage des scores, sonde hors ligne du corpus tenu à l'écart du réglage. L'interface ne force ni un tour non noté ni un échec de plan ; un plan réussi ne prouve pas que la panique aurait offert le bon outil. |
| Lot 7 : une sorte d'item que seule une API plus récente nommerait, une archive malformée, deux décisions dans la même tâche | Tests du décodeur, des deux portes et du hook ; E2E hermétiques. L'interface ne fabrique ni une sorte future ni deux appels dans la même tâche ; un double clic réel peut passer même sans le verrou. |
| Coûts et quotas | Plafonds existants, partage du budget de suggestions par argument et absence d’appel LLM auxiliaire dans le linking. Aucun tarif ou nombre de tokens exact n’est déduit de la seule réponse. |
| Métadonnées internes et reprise sérialisée | Tests de round-trip et projections Pipeline/ReAct, cartes et autres consommateurs. L’absence visuelle ne prouve pas l’absence dans tous les transports. |

Le lot 4 distingue l’autorisation de réutiliser une observation de sa fraîcheur fournisseur : après désactivation/réactivation, l’ancienne preuve ne suffit plus ; une nouvelle lecture autorisée peut encore servir un cache dont le TTL reste valable, tant que la politique de fraîcheur le permet. Aucune relecture physique systématique ni transaction globale avec le fournisseur n’est promise. La revue manuelle ne remplace pas les gardes d’intégrité du registre et de l’ontologie, et ne qualifie pas les lots 5 à 8.

Les commandes, résultats automatisés, limites et revue de code figurent dans le [journal d’implémentation](2026-11-29-native-semantic-implementation.md). Ce protocole n’est pas un relevé de tests déjà réalisés.

## Relevé et remise en état

Consigner une ligne par scénario et moteur :

| Scénario | Mode choisi | Fournisseur | Objet témoin | Verdict | Attendu / observé | Heure et discussion |
|---|---|---|---|---|---|---|
| UI-xx | Pipeline / ReAct | Nom | Nom test | Réussi / Échec / Non exécuté / Non concluant | État source avant/après ; refus éventuel | Référence locale |

Pour un refus attendu, vérifier aussi l’absence d’écriture. Pour un défaut, conserver le prompt exact, la réponse, le choix de confirmation et l’état de la source ; masquer les données personnelles avant tout partage. Une capture de « c’est fait » n’est pas une preuve d’effet.

Restaurer le mode et les éventuels réglages changés ; rétablir les adresses des contacts ; retirer les seuls contacts, tâches et événements créés pour les essais ; supprimer les seuls brouillons de test ; restaurer les fichiers mis à la corbeille ; retirer les seules copies de documents et de tableurs utilisées. Vérifier l’état source après nettoyage. Garder les discussions de test le temps de la revue, sans effacer l’historique principal.

## Traçabilité de la préparation

Routes, libellés et gestes revérifiés dans le code, sans navigateur ni appel fournisseur :

- `apps/web/src/components/execution-mode-menu.tsx`, `hooks/useExecutionModePreference.ts`, `app/[lng]/dashboard/DashboardLayoutClient.tsx` : menu, persistance, attente et présence dans l’en-tête.
- `apps/web/src/components/chat/ConversationCreateDialog.tsx`, `ConversationSwitcher.tsx`, `HitlActionCard.tsx`, `ChatInput.tsx` : discussions, décisions et pièce jointe.
- `apps/web/src/lib/dashboard-nav.ts`, `settings-sections.ts`, `locales/fr/translation.json` et routes `app/[lng]/dashboard/{chat,settings,sms,tools/*}/page.tsx` : destinations et traductions.
- `apps/web/src/components/workbench/calendar/EventDetail.tsx`, `apps/api/src/domains/workbench/features.py`, `agents/tools/calendar_series.py` : portée occurrence/série ; la disponibilité publiée partage la déclaration fournisseur.
- `apps/web/src/components/workbench/files/FileDetail.tsx`, `FilesTool.tsx`, `apps/api/src/domains/agents/drive/delete_manifest.py` : vue corbeille, restauration et suppression confirmée récupérable.
- `apps/api/src/domains/agents/emails/mailbox_drafts_manifests.py`, `tools/mailbox_drafts_tools.py` : transfert enregistré, pièces jointes d’origine et supplémentaires, pas d’envoi.
- `apps/api/src/domains/agents/places/catalogue_manifests.py` : détails, recherche légère et rafraîchissement ; le prompt ne force pas le dispatch.
- `apps/web/src/components/settings/SmsSettings.tsx`, `components/sms/SmsSearchForm.tsx`, `lib/sms/availability.ts`, `apps/api/src/domains/agents/sms/{catalogue_manifests,schemas}.py`, `tools/sms_tools.py` : disponibilité, consentement, mots entiers, sélection exacte et lecture paginée.
- Brouillons de préparation et journaux de qualification conservés dans `output/native-semantic-implementation-20261129/`. Les résultats des contrôles restent distincts de ce protocole.
- `apps/api/src/domains/agents/tools/{contact_source,task_source,draft_source_preview}.py`, `domains/connectors/clients/normalizers/event_location.py` : conservation de la source et qualification des lieux.
- `apps/web/src/components/workbench/tasks/TasksTool.tsx`, `apps/web/locales/fr/translation.json` : liste sélectionnée et libellé de création de tâche.

À confirmer sur l’instance lors de l’exécution : activation des services, droits des agendas, dossier de brouillons, outils effectivement choisis, contexte de la discussion, disponibilité des deux SMS et état réel du fournisseur. Aucun de ces faits d’instance n’est inféré de la présence du code.
