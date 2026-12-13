"""Central i18n for operations runs (the Claude CLI on a host, ADR-408).

Every sentence a person reads about a run that was not written by a model:
why a run failed, by its code, and what the late delivery of a run says when
its answer arrives after the turn that asked for it. All 6 supported
languages, keyed by the backend canonical codes (``zh-CN``); every lookup
resolves its language — normalised when given, the declared one when absent
(ADR-323).

A failure code is a bounded word produced by the host's kit, by the transport
or by the run service; each has ONE sentence here, and a code nobody listed
still says that the run failed and which code it carries.

Data module (like ``core/i18n_*``): no domain imports, exempt from the size
ratchet.
"""

from __future__ import annotations

from src.core.i18n import resolve_language

# ============================================================================
# Why a run failed, by its code.
# ============================================================================

FAILURE_REASONS: dict[str, dict[str, str]] = {
    "en": {
        "auth": "The Claude CLI's credential was refused. Set a valid one in Administration › Operations.",
        "rate_limited": "The Claude account the CLI runs on has reached its usage limit. Try again once it resets.",
        "provider": "The model provider answered with an error. Try again in a moment.",
        "timeout": "The task ran longer than its time limit and was stopped on the host.",
        "cli_error": "The Claude CLI ended with an error on the host.",
        "policy_inactive": "The host's safety rules could not be confirmed during this run, so its report is withheld. Run the host's self-test from Administration › Operations.",
        "launch_failed": "The Claude CLI could not be started on the host.",
        "interrupted": "The run was cut short before it could report. A restart of the host, or of its services, ends a run this way.",
        "busy": "Another task is already running on this host. Try again once it has ended.",
        "cli_missing": "The Claude CLI is not installed on this host.",
        "cli_unusable": "The update ended, but the Claude CLI no longer starts on this host: nothing runs there until it is repaired. Run the kit's installer again on the host.",
        "selftest_required": "The host has not passed its self-test, so nothing was run on it. See Administration › Operations.",
        "selftest_failed": "The host did not pass its self-test, so nothing was run on it. See Administration › Operations.",
        "invalid_request": "The host refused the request as malformed.",
        "protocol_mismatch": "The operations kit installed on the host does not match this version of LIA. Reinstall the kit on the host.",
        "gate_failed": "The operations kit failed on the host.",
        "unknown_run": "The host has no trace of this task: it never started there, and nothing was changed.",
        "host_unreachable": "The host could not be reached.",
        "host_key": "The host answered with another key than the one recorded when the kit was installed. Nothing was sent to it.",
        "host_auth": "The host refused LIA's key.",
        "gate_timeout": "The host did not answer in time.",
        "gate_protocol": "The host answered in a form LIA does not understand.",
        "gate_configuration": "LIA's access to this host is incomplete: a key file is missing.",
        "verdict_unreadable": "The host's answer could not be read, so nothing of it is shown.",
        "no_credential": "No credential is set for the Claude CLI. Set one in Administration › Operations.",
        "no_server": "No host is declared for operations tasks.",
        "unknown_server": "No host of that name is declared.",
        "servers_invalid": "The declaration of the hosts is not valid, so none can be reached. See Administration › Operations.",
        "abandoned": "An administrator closed this task's record without a result: its host could not be asked. What it did there, if anything, is not known.",
        "fallback": "The task failed ({code}).",
    },
    "fr": {
        "auth": "L'identifiant du CLI Claude a été refusé. Renseigne-en un valide dans Administration › Opérations.",
        "rate_limited": "Le compte Claude utilisé par le CLI a atteint sa limite d'utilisation. Réessaie après sa réinitialisation.",
        "provider": "Le fournisseur du modèle a répondu par une erreur. Réessaie dans un instant.",
        "timeout": "La tâche a dépassé sa durée maximale et a été arrêtée sur l'hôte.",
        "cli_error": "Le CLI Claude s'est terminé sur une erreur sur l'hôte.",
        "policy_inactive": "Les règles de sécurité de l'hôte n'ont pas pu être confirmées pendant cette exécution : son rapport est retenu. Lance l'auto-test de l'hôte depuis Administration › Opérations.",
        "launch_failed": "Le CLI Claude n'a pas pu être démarré sur l'hôte.",
        "interrupted": "L'exécution a été interrompue avant de pouvoir rendre compte. Un redémarrage de l'hôte, ou de ses services, termine une exécution ainsi.",
        "busy": "Une autre tâche est déjà en cours sur cet hôte. Réessaie quand elle sera terminée.",
        "cli_missing": "Le CLI Claude n'est pas installé sur cet hôte.",
        "cli_unusable": "La mise à jour s'est terminée, mais le CLI Claude ne démarre plus sur cet hôte : rien ne s'y exécute tant qu'il n'est pas réparé. Relance l'installeur du kit sur l'hôte.",
        "selftest_required": "L'hôte n'a pas réussi son auto-test : rien n'y a été exécuté. Voir Administration › Opérations.",
        "selftest_failed": "L'hôte n'a pas réussi son auto-test : rien n'y a été exécuté. Voir Administration › Opérations.",
        "invalid_request": "L'hôte a refusé la demande, jugée mal formée.",
        "protocol_mismatch": "Le kit d'opérations installé sur l'hôte ne correspond pas à cette version de LIA. Réinstalle le kit sur l'hôte.",
        "gate_failed": "Le kit d'opérations a échoué sur l'hôte.",
        "unknown_run": "L'hôte n'a aucune trace de cette tâche : elle n'y a jamais démarré, et rien n'a été modifié.",
        "host_unreachable": "L'hôte n'a pas pu être joint.",
        "host_key": "L'hôte a répondu avec une autre clé que celle enregistrée à l'installation du kit. Rien ne lui a été envoyé.",
        "host_auth": "L'hôte a refusé la clé de LIA.",
        "gate_timeout": "L'hôte n'a pas répondu à temps.",
        "gate_protocol": "L'hôte a répondu sous une forme que LIA ne comprend pas.",
        "gate_configuration": "L'accès de LIA à cet hôte est incomplet : un fichier de clé est manquant.",
        "verdict_unreadable": "La réponse de l'hôte n'a pas pu être lue : rien n'en est montré.",
        "no_credential": "Aucun identifiant n'est renseigné pour le CLI Claude. Renseigne-en un dans Administration › Opérations.",
        "no_server": "Aucun hôte n'est déclaré pour les tâches d'opérations.",
        "unknown_server": "Aucun hôte de ce nom n'est déclaré.",
        "servers_invalid": "La déclaration des hôtes n'est pas valide : aucun ne peut être joint. Voir Administration › Opérations.",
        "abandoned": "Un administrateur a clos cette tâche sans résultat : son hôte n'a pas pu être interrogé. Ce qu'elle y a fait, le cas échéant, n'est pas connu.",
        "fallback": "La tâche a échoué ({code}).",
    },
    "de": {
        "auth": "Die Zugangsdaten der Claude-CLI wurden abgelehnt. Hinterlege gültige unter Administration › Betrieb.",
        "rate_limited": "Das Claude-Konto, das die CLI nutzt, hat sein Nutzungslimit erreicht. Versuche es nach dem Zurücksetzen erneut.",
        "provider": "Der Modellanbieter hat mit einem Fehler geantwortet. Versuche es gleich noch einmal.",
        "timeout": "Die Aufgabe hat ihr Zeitlimit überschritten und wurde auf dem Host beendet.",
        "cli_error": "Die Claude-CLI wurde auf dem Host mit einem Fehler beendet.",
        "policy_inactive": "Die Sicherheitsregeln des Hosts konnten während dieses Laufs nicht bestätigt werden; sein Bericht wird zurückgehalten. Starte den Selbsttest des Hosts unter Administration › Betrieb.",
        "launch_failed": "Die Claude-CLI konnte auf dem Host nicht gestartet werden.",
        "interrupted": "Der Lauf wurde abgebrochen, bevor er berichten konnte. Ein Neustart des Hosts oder seiner Dienste beendet einen Lauf auf diese Weise.",
        "busy": "Auf diesem Host läuft bereits eine andere Aufgabe. Versuche es erneut, sobald sie beendet ist.",
        "cli_missing": "Die Claude-CLI ist auf diesem Host nicht installiert.",
        "cli_unusable": "Die Aktualisierung ist beendet, aber die Claude-CLI startet auf diesem Host nicht mehr: Dort läuft nichts, bis sie repariert ist. Führe das Installationsprogramm des Kits auf dem Host erneut aus.",
        "selftest_required": "Der Host hat seinen Selbsttest nicht bestanden; es wurde nichts ausgeführt. Siehe Administration › Betrieb.",
        "selftest_failed": "Der Host hat seinen Selbsttest nicht bestanden; es wurde nichts ausgeführt. Siehe Administration › Betrieb.",
        "invalid_request": "Der Host hat die Anfrage als fehlerhaft abgelehnt.",
        "protocol_mismatch": "Das auf dem Host installierte Betriebs-Kit passt nicht zu dieser LIA-Version. Installiere das Kit auf dem Host neu.",
        "gate_failed": "Das Betriebs-Kit ist auf dem Host fehlgeschlagen.",
        "unknown_run": "Der Host kennt diese Aufgabe nicht: Dort wurde sie nie gestartet, und nichts wurde verändert.",
        "host_unreachable": "Der Host war nicht erreichbar.",
        "host_key": "Der Host hat mit einem anderen Schlüssel geantwortet als dem bei der Installation des Kits hinterlegten. Es wurde nichts an ihn gesendet.",
        "host_auth": "Der Host hat den Schlüssel von LIA abgelehnt.",
        "gate_timeout": "Der Host hat nicht rechtzeitig geantwortet.",
        "gate_protocol": "Der Host hat in einer Form geantwortet, die LIA nicht versteht.",
        "gate_configuration": "Der Zugang von LIA zu diesem Host ist unvollständig: Eine Schlüsseldatei fehlt.",
        "verdict_unreadable": "Die Antwort des Hosts konnte nicht gelesen werden; nichts davon wird angezeigt.",
        "no_credential": "Für die Claude-CLI sind keine Zugangsdaten hinterlegt. Hinterlege sie unter Administration › Betrieb.",
        "no_server": "Für Betriebsaufgaben ist kein Host deklariert.",
        "unknown_server": "Es ist kein Host mit diesem Namen deklariert.",
        "servers_invalid": "Die Deklaration der Hosts ist ungültig; keiner kann erreicht werden. Siehe Administration › Betrieb.",
        "abandoned": "Ein Administrator hat diese Aufgabe ohne Ergebnis geschlossen, weil ihr Host nicht befragt werden konnte. Was sie dort gegebenenfalls getan hat, ist nicht bekannt.",
        "fallback": "Die Aufgabe ist fehlgeschlagen ({code}).",
    },
    "es": {
        "auth": "La credencial de la CLI de Claude fue rechazada. Indica una válida en Administración › Operaciones.",
        "rate_limited": "La cuenta de Claude que usa la CLI alcanzó su límite de uso. Inténtalo de nuevo cuando se restablezca.",
        "provider": "El proveedor del modelo respondió con un error. Inténtalo de nuevo en un momento.",
        "timeout": "La tarea superó su tiempo máximo y fue detenida en el host.",
        "cli_error": "La CLI de Claude terminó con un error en el host.",
        "policy_inactive": "No se pudieron confirmar las reglas de seguridad del host durante esta ejecución, por lo que su informe se retiene. Ejecuta la autoprueba del host desde Administración › Operaciones.",
        "launch_failed": "No se pudo iniciar la CLI de Claude en el host.",
        "interrupted": "La ejecución se interrumpió antes de poder informar. Un reinicio del host, o de sus servicios, termina una ejecución de este modo.",
        "busy": "Ya hay otra tarea en curso en este host. Inténtalo de nuevo cuando termine.",
        "cli_missing": "La CLI de Claude no está instalada en este host.",
        "cli_unusable": "La actualización terminó, pero la CLI de Claude ya no arranca en este host: nada se ejecuta en él hasta que se repare. Vuelve a ejecutar el instalador del kit en el host.",
        "selftest_required": "El host no ha superado su autoprueba, así que no se ejecutó nada en él. Consulta Administración › Operaciones.",
        "selftest_failed": "El host no ha superado su autoprueba, así que no se ejecutó nada en él. Consulta Administración › Operaciones.",
        "invalid_request": "El host rechazó la solicitud por estar mal formada.",
        "protocol_mismatch": "El kit de operaciones instalado en el host no corresponde a esta versión de LIA. Reinstala el kit en el host.",
        "gate_failed": "El kit de operaciones falló en el host.",
        "unknown_run": "El host no tiene rastro de esta tarea: nunca se inició allí y no se modificó nada.",
        "host_unreachable": "No se pudo contactar con el host.",
        "host_key": "El host respondió con una clave distinta de la registrada al instalar el kit. No se le envió nada.",
        "host_auth": "El host rechazó la clave de LIA.",
        "gate_timeout": "El host no respondió a tiempo.",
        "gate_protocol": "El host respondió de una forma que LIA no entiende.",
        "gate_configuration": "El acceso de LIA a este host está incompleto: falta un archivo de clave.",
        "verdict_unreadable": "No se pudo leer la respuesta del host, así que no se muestra nada de ella.",
        "no_credential": "No hay ninguna credencial configurada para la CLI de Claude. Indica una en Administración › Operaciones.",
        "no_server": "No hay ningún host declarado para las tareas de operaciones.",
        "unknown_server": "No hay ningún host declarado con ese nombre.",
        "servers_invalid": "La declaración de los hosts no es válida, así que no se puede contactar con ninguno. Consulta Administración › Operaciones.",
        "abandoned": "Un administrador cerró esta tarea sin resultado: no se pudo consultar a su host. Lo que haya hecho allí, si hizo algo, no se conoce.",
        "fallback": "La tarea falló ({code}).",
    },
    "it": {
        "auth": "La credenziale della CLI di Claude è stata rifiutata. Impostane una valida in Amministrazione › Operazioni.",
        "rate_limited": "L'account Claude usato dalla CLI ha raggiunto il limite di utilizzo. Riprova dopo il suo azzeramento.",
        "provider": "Il fornitore del modello ha risposto con un errore. Riprova tra un momento.",
        "timeout": "L'attività ha superato il tempo massimo ed è stata fermata sull'host.",
        "cli_error": "La CLI di Claude è terminata con un errore sull'host.",
        "policy_inactive": "Le regole di sicurezza dell'host non hanno potuto essere confermate durante questa esecuzione: il suo rapporto viene trattenuto. Avvia l'autotest dell'host da Amministrazione › Operazioni.",
        "launch_failed": "Non è stato possibile avviare la CLI di Claude sull'host.",
        "interrupted": "L'esecuzione è stata interrotta prima di poter riferire. Un riavvio dell'host, o dei suoi servizi, termina un'esecuzione in questo modo.",
        "busy": "Su questo host è già in corso un'altra attività. Riprova quando sarà terminata.",
        "cli_missing": "La CLI di Claude non è installata su questo host.",
        "cli_unusable": "L'aggiornamento è terminato, ma la CLI di Claude non si avvia più su questo host: lì non viene eseguito nulla finché non viene riparata. Esegui di nuovo il programma di installazione del kit sull'host.",
        "selftest_required": "L'host non ha superato l'autotest: non vi è stato eseguito nulla. Vedi Amministrazione › Operazioni.",
        "selftest_failed": "L'host non ha superato l'autotest: non vi è stato eseguito nulla. Vedi Amministrazione › Operazioni.",
        "invalid_request": "L'host ha rifiutato la richiesta perché malformata.",
        "protocol_mismatch": "Il kit operativo installato sull'host non corrisponde a questa versione di LIA. Reinstalla il kit sull'host.",
        "gate_failed": "Il kit operativo ha avuto un errore sull'host.",
        "unknown_run": "L'host non ha traccia di questa attività: non vi è mai stata avviata e nulla è stato modificato.",
        "host_unreachable": "Non è stato possibile raggiungere l'host.",
        "host_key": "L'host ha risposto con una chiave diversa da quella registrata all'installazione del kit. Non gli è stato inviato nulla.",
        "host_auth": "L'host ha rifiutato la chiave di LIA.",
        "gate_timeout": "L'host non ha risposto in tempo.",
        "gate_protocol": "L'host ha risposto in una forma che LIA non comprende.",
        "gate_configuration": "L'accesso di LIA a questo host è incompleto: manca un file di chiave.",
        "verdict_unreadable": "Non è stato possibile leggere la risposta dell'host: non ne viene mostrato nulla.",
        "no_credential": "Nessuna credenziale è impostata per la CLI di Claude. Impostane una in Amministrazione › Operazioni.",
        "no_server": "Nessun host è dichiarato per le attività operative.",
        "unknown_server": "Nessun host con questo nome è dichiarato.",
        "servers_invalid": "La dichiarazione degli host non è valida: nessuno può essere raggiunto. Vedi Amministrazione › Operazioni.",
        "abandoned": "Un amministratore ha chiuso questa attività senza risultato: non è stato possibile interrogare il suo host. Ciò che vi ha eventualmente fatto non è noto.",
        "fallback": "L'attività non è riuscita ({code}).",
    },
    "zh-CN": {
        "auth": "Claude CLI 的凭据被拒绝。请在“管理 › 运维”中设置有效的凭据。",
        "rate_limited": "CLI 使用的 Claude 账户已达到用量上限。请在其重置后重试。",
        "provider": "模型提供方返回了错误。请稍后重试。",
        "timeout": "任务超出了时间上限，已在主机上被停止。",
        "cli_error": "Claude CLI 在主机上以错误结束。",
        "policy_inactive": "本次运行期间无法确认主机的安全规则，因此其报告被保留不予显示。请在“管理 › 运维”中运行主机自检。",
        "launch_failed": "无法在主机上启动 Claude CLI。",
        "interrupted": "运行在报告之前被中断。重启主机或其服务会以这种方式结束运行。",
        "busy": "该主机上已有另一项任务在运行。请在其结束后重试。",
        "cli_missing": "该主机上未安装 Claude CLI。",
        "cli_unusable": "更新已结束，但 Claude CLI 在此主机上已无法启动：修复之前，该主机上不会执行任何任务。请在主机上重新运行套件的安装程序。",
        "selftest_required": "主机尚未通过自检，因此未在其上执行任何操作。请查看“管理 › 运维”。",
        "selftest_failed": "主机未通过自检，因此未在其上执行任何操作。请查看“管理 › 运维”。",
        "invalid_request": "主机以格式不正确为由拒绝了请求。",
        "protocol_mismatch": "主机上安装的运维套件与此版本的 LIA 不匹配。请在主机上重新安装套件。",
        "gate_failed": "运维套件在主机上发生故障。",
        "unknown_run": "主机上没有这项任务的任何记录：它从未在那里启动，也没有任何改动。",
        "host_unreachable": "无法连接到主机。",
        "host_key": "主机返回的密钥与安装套件时记录的不同。未向其发送任何内容。",
        "host_auth": "主机拒绝了 LIA 的密钥。",
        "gate_timeout": "主机未及时响应。",
        "gate_protocol": "主机以 LIA 无法理解的形式作出了响应。",
        "gate_configuration": "LIA 对该主机的访问配置不完整：缺少密钥文件。",
        "verdict_unreadable": "无法读取主机的答复，因此不显示其任何内容。",
        "no_credential": "尚未为 Claude CLI 设置凭据。请在“管理 › 运维”中设置。",
        "no_server": "尚未为运维任务声明任何主机。",
        "unknown_server": "没有声明该名称的主机。",
        "servers_invalid": "主机声明无效，因此无法连接任何主机。请查看“管理 › 运维”。",
        "abandoned": "管理员在没有结果的情况下关闭了这项任务：无法向其主机查询。它在主机上是否做过什么、做了什么，均不得而知。",
        "fallback": "任务失败（{code}）。",
    },
}


def get_failure_reason(code: str | None, language: str | None) -> str:
    """The sentence a failure code stands for, in the person's language.

    Args:
        code: The failure's bounded code.
        language: The person's language; the declared one when absent.

    Returns:
        The code's sentence; for a code nobody listed, a sentence that names it.
    """
    reasons = FAILURE_REASONS.get(resolve_language(language), FAILURE_REASONS["en"])
    known = reasons.get(code or "")
    return known if known else reasons["fallback"].format(code=code or "unknown")


# ============================================================================
# Why the host refused a command, by the rule that refused it.
# ============================================================================
# The host's kit names the rule and states its reason in technical English, for
# the model that typed the command. A person reads the reason here, in their
# language. The keys are the kit's rule ids — the hard rules of its policy file
# and the four rules of its verdict — and a guard holds the two sets equal
# (``test_kit_guard.py``); a rule a newer kit adds before this table knows it is
# said in the kit's own words.

REFUSAL_REASONS: dict[str, dict[str, str]] = {
    "en": {
        "host-power-off": "Powering the host off would leave nobody able to bring it back remotely. To restart it, the one command is `sudo reboot`, under your confirmation.",
        "data-volume-destroy": "Removing Docker volumes destroys the instance's data.",
        "container-or-image-destroy": "Removing a container, an image, a network, a swarm service or the build cache is a removal: it never runs from here. Stopping, starting and restarting a container remain possible under your confirmation.",
        "arbitrary-container": "A new, privileged or root container is full control of the host.",
        "docker-global-option": "Docker is called plainly, its subcommand first: an option placed before it hides what runs, or points at another Docker.",
        "data-write": "Destroying or overwriting the instance's data cannot be undone: rows deleted, tables dropped, truncated or altered, values overwritten. A row added waits for your confirmation.",
        "filesystem-destroy": "A removal cannot be undone: a file, a directory, a backup, a disk's content, a log's history.",
        "api-delete": "Deleting through a service's API cannot be undone: a dashboard, a silence, metric series, log streams.",
        "network-destroy": "Flushing or deleting the host's firewall rules, routes, addresses, links or network connections, or removing its tunnel, its certificates or its network identity, can cut it off, with nobody able to reach it again remotely.",
        "work-discard": "Discarding work nobody committed, rewriting a history or deleting a branch cannot be undone.",
        "package-removal": "Removing a package, or emptying its cache, is a removal: it never runs from here. Installing one waits for your confirmation.",
        "self-tamper": "The operations kit, the CLI it runs, its account and the host's access rules may be read, never changed from inside a task.",
        "remote-code-or-shell": "Running downloaded code, or opening a shell, a raw connection or a copy to another machine, is not done from a task.",
        "privilege": "This account has no root access but the host's reboot, typed as `sudo reboot` alone.",
        "computed-program": "This command's program is computed when it runs (a variable, a substitution, code handed to eval or to a shell through its input): nobody can see beforehand what it would do. Ask for it again with the program named.",
        "cli-refused": "The CLI refused this command although it had been approved.",
        "unchecked": "The host's safety check did not answer for this command, so it is not offered for approval.",
        "not-one-line": "An approval holds on a single line: ask for these commands again, one per line.",
        "too-long": "This command is too long to be approved as it is: ask for it again as shorter commands.",
    },
    "fr": {
        "host-power-off": "Éteindre l'hôte ne laisserait personne pour le rallumer à distance. Pour le redémarrer, la seule commande est `sudo reboot`, avec ton accord.",
        "data-volume-destroy": "Supprimer des volumes Docker détruit les données de l'instance.",
        "container-or-image-destroy": "Supprimer un conteneur, une image, un réseau, un service swarm ou le cache de construction est une suppression : cela ne s'exécute jamais d'ici. Arrêter, démarrer et redémarrer un conteneur restent possibles avec ton accord.",
        "arbitrary-container": "Un conteneur nouveau, privilégié ou lancé en root donne le contrôle complet de l'hôte.",
        "docker-global-option": "Docker s'appelle simplement, la sous-commande en premier : une option placée avant elle masque ce qui s'exécute, ou vise un autre Docker.",
        "data-write": "Détruire ou écraser les données de l'instance ne se rattrape pas : lignes supprimées, tables supprimées, vidées ou modifiées, valeurs écrasées. Ajouter une ligne attend ton accord.",
        "filesystem-destroy": "Une suppression ne se rattrape pas : un fichier, un dossier, une sauvegarde, le contenu d'un disque, l'historique d'un journal.",
        "api-delete": "Supprimer par l'API d'un service ne se rattrape pas : un tableau de bord, une sourdine, des séries de métriques, des flux de journaux.",
        "network-destroy": "Vider ou supprimer les règles de pare-feu, les routes, les adresses, les liens ou les connexions réseau de l'hôte, ou retirer son tunnel, ses certificats ou son identité réseau, peut le couper du réseau, sans que personne puisse le rejoindre à distance.",
        "work-discard": "Abandonner un travail non commité, réécrire un historique ou supprimer une branche ne se rattrape pas.",
        "package-removal": "Supprimer un paquet, ou vider son cache, est une suppression : cela ne s'exécute jamais d'ici. En installer un attend ton accord.",
        "self-tamper": "Le kit d'opérations, le CLI qu'il lance, son compte et les règles d'accès de l'hôte se lisent, mais ne se modifient jamais depuis une tâche.",
        "remote-code-or-shell": "Exécuter du code téléchargé, ouvrir un shell, une connexion brute ou une copie vers une autre machine ne se fait pas depuis une tâche.",
        "privilege": "Ce compte n'a aucun accès root, sauf le redémarrage de l'hôte, saisi tel quel : `sudo reboot`.",
        "computed-program": "Le programme de cette commande se calcule au moment où elle s'exécute (une variable, une substitution, du code passé à eval ou à un shell par son entrée) : personne ne peut voir à l'avance ce qu'elle ferait. Redemande-la en nommant le programme.",
        "cli-refused": "Le CLI a refusé cette commande alors qu'elle avait été approuvée.",
        "unchecked": "Le contrôle de sécurité de l'hôte n'a pas répondu pour cette commande : elle n'est donc pas proposée à l'approbation.",
        "not-one-line": "Un accord tient sur une seule ligne : redemande ces commandes, une par ligne.",
        "too-long": "Cette commande est trop longue pour être approuvée telle quelle : redemande-la en commandes plus courtes.",
    },
    "de": {
        "host-power-off": "Den Host auszuschalten ließe niemanden zurück, der ihn aus der Ferne wieder einschalten könnte. Für einen Neustart gibt es nur den Befehl `sudo reboot`, mit deiner Zustimmung.",
        "data-volume-destroy": "Das Entfernen von Docker-Volumes zerstört die Daten der Instanz.",
        "container-or-image-destroy": "Einen Container, ein Image, ein Netzwerk, einen Swarm-Dienst oder den Build-Cache zu entfernen ist ein Löschen: Das läuft nie von hier aus. Einen Container stoppen, starten und neu starten bleibt mit deiner Zustimmung möglich.",
        "arbitrary-container": "Ein neuer, privilegierter oder als root gestarteter Container bedeutet die volle Kontrolle über den Host.",
        "docker-global-option": "Docker wird schlicht aufgerufen, der Unterbefehl zuerst: Eine Option davor verbirgt, was läuft, oder zielt auf ein anderes Docker.",
        "data-write": "Die Daten der Instanz zu zerstören oder zu überschreiben lässt sich nicht rückgängig machen: gelöschte Zeilen, gelöschte, geleerte oder geänderte Tabellen, überschriebene Werte. Eine Zeile hinzuzufügen wartet auf deine Zustimmung.",
        "filesystem-destroy": "Ein Löschen lässt sich nicht rückgängig machen: eine Datei, ein Verzeichnis, eine Sicherung, der Inhalt eines Datenträgers, der Verlauf eines Protokolls.",
        "api-delete": "Über die API eines Dienstes zu löschen lässt sich nicht rückgängig machen: ein Dashboard, eine Stummschaltung, Metrikreihen, Protokollströme.",
        "network-destroy": "Die Firewall-Regeln, Routen, Adressen, Verbindungen oder Netzwerkprofile des Hosts zu leeren oder zu löschen oder seinen Tunnel, seine Zertifikate oder seine Netzwerkidentität zu entfernen, kann ihn abschneiden, ohne dass ihn noch jemand aus der Ferne erreicht.",
        "work-discard": "Nicht committete Arbeit zu verwerfen, einen Verlauf umzuschreiben oder einen Branch zu löschen lässt sich nicht rückgängig machen.",
        "package-removal": "Ein Paket zu entfernen oder seinen Cache zu leeren ist ein Löschen: Das läuft nie von hier aus. Eines zu installieren wartet auf deine Zustimmung.",
        "self-tamper": "Das Betriebs-Kit, die CLI, die es startet, sein Konto und die Zugriffsregeln des Hosts dürfen gelesen, aber nie aus einer Aufgabe heraus geändert werden.",
        "remote-code-or-shell": "Heruntergeladenen Code auszuführen, eine Shell oder eine Rohverbindung zu öffnen oder auf einen anderen Rechner zu kopieren geschieht nicht aus einer Aufgabe heraus.",
        "privilege": "Dieses Konto hat keinen Root-Zugriff außer dem Neustart des Hosts, genau so eingegeben: `sudo reboot`.",
        "computed-program": "Das Programm dieses Befehls wird erst beim Ausführen berechnet (eine Variable, eine Ersetzung, Code, der an eval oder über seine Eingabe an eine Shell geht): Niemand kann vorher sehen, was er tun würde. Fordere ihn mit dem genannten Programm erneut an.",
        "cli-refused": "Die CLI hat diesen Befehl abgelehnt, obwohl er genehmigt war.",
        "unchecked": "Die Sicherheitsprüfung des Hosts hat für diesen Befehl nicht geantwortet; er wird daher nicht zur Genehmigung angeboten.",
        "not-one-line": "Eine Zustimmung gilt für genau eine Zeile: Fordere diese Befehle erneut an, einen pro Zeile.",
        "too-long": "Dieser Befehl ist zu lang, um so genehmigt zu werden: Fordere ihn in kürzeren Befehlen erneut an.",
    },
    "es": {
        "host-power-off": "Apagar el host no dejaría a nadie para volver a encenderlo a distancia. Para reiniciarlo, el único comando es `sudo reboot`, con tu aprobación.",
        "data-volume-destroy": "Eliminar volúmenes de Docker destruye los datos de la instancia.",
        "container-or-image-destroy": "Eliminar un contenedor, una imagen, una red, un servicio swarm o la caché de compilación es una eliminación: nunca se ejecuta desde aquí. Detener, iniciar y reiniciar un contenedor siguen siendo posibles con tu aprobación.",
        "arbitrary-container": "Un contenedor nuevo, privilegiado o ejecutado como root da el control total del host.",
        "docker-global-option": "Docker se invoca de forma simple, con el subcomando primero: una opción colocada antes oculta lo que se ejecuta, o apunta a otro Docker.",
        "data-write": "Destruir o sobrescribir los datos de la instancia no tiene vuelta atrás: filas eliminadas, tablas eliminadas, vaciadas o modificadas, valores sobrescritos. Añadir una fila espera tu aprobación.",
        "filesystem-destroy": "Una eliminación no tiene vuelta atrás: un archivo, una carpeta, una copia de seguridad, el contenido de un disco, el historial de un registro.",
        "api-delete": "Eliminar a través de la API de un servicio no tiene vuelta atrás: un panel, un silencio, series de métricas, flujos de registros.",
        "network-destroy": "Vaciar o eliminar las reglas de cortafuegos, las rutas, las direcciones, los enlaces o las conexiones de red del host, o retirar su túnel, sus certificados o su identidad de red, puede aislarlo, sin que nadie pueda volver a alcanzarlo a distancia.",
        "work-discard": "Descartar un trabajo sin confirmar, reescribir un historial o eliminar una rama no tiene vuelta atrás.",
        "package-removal": "Eliminar un paquete, o vaciar su caché, es una eliminación: nunca se ejecuta desde aquí. Instalar uno espera tu aprobación.",
        "self-tamper": "El kit de operaciones, la CLI que ejecuta, su cuenta y las reglas de acceso del host se pueden leer, pero nunca se modifican desde una tarea.",
        "remote-code-or-shell": "Ejecutar código descargado, abrir un shell o una conexión en bruto, o copiar a otra máquina no se hace desde una tarea.",
        "privilege": "Esta cuenta no tiene acceso root, salvo el reinicio del host, escrito tal cual: `sudo reboot`.",
        "computed-program": "El programa de este comando se calcula al ejecutarse (una variable, una sustitución, código pasado a eval o a un shell por su entrada): nadie puede ver de antemano lo que haría. Vuelve a pedirlo nombrando el programa.",
        "cli-refused": "La CLI rechazó este comando aunque había sido aprobado.",
        "unchecked": "El control de seguridad del host no respondió para este comando, así que no se ofrece para aprobación.",
        "not-one-line": "Una aprobación ocupa una sola línea: vuelve a pedir estos comandos, uno por línea.",
        "too-long": "Este comando es demasiado largo para aprobarse tal cual: vuelve a pedirlo en comandos más cortos.",
    },
    "it": {
        "host-power-off": "Spegnere l'host non lascerebbe nessuno in grado di riaccenderlo da remoto. Per riavviarlo, l'unico comando è `sudo reboot`, con la tua approvazione.",
        "data-volume-destroy": "Rimuovere i volumi Docker distrugge i dati dell'istanza.",
        "container-or-image-destroy": "Rimuovere un container, un'immagine, una rete, un servizio swarm o la cache di build è una rimozione: non viene mai eseguita da qui. Fermare, avviare e riavviare un container restano possibili con la tua approvazione.",
        "arbitrary-container": "Un container nuovo, privilegiato o avviato come root dà il controllo completo dell'host.",
        "docker-global-option": "Docker si richiama in modo semplice, con il sottocomando per primo: un'opzione messa prima nasconde ciò che viene eseguito, o punta a un altro Docker.",
        "data-write": "Distruggere o sovrascrivere i dati dell'istanza non si può annullare: righe eliminate, tabelle eliminate, svuotate o modificate, valori sovrascritti. Aggiungere una riga attende la tua approvazione.",
        "filesystem-destroy": "Una rimozione non si può annullare: un file, una cartella, un backup, il contenuto di un disco, la cronologia di un registro.",
        "api-delete": "Eliminare tramite l'API di un servizio non si può annullare: una dashboard, un silenziamento, serie di metriche, flussi di log.",
        "network-destroy": "Svuotare o eliminare le regole del firewall, le rotte, gli indirizzi, i collegamenti o le connessioni di rete dell'host, o rimuoverne il tunnel, i certificati o l'identità di rete, può isolarlo, senza che nessuno possa più raggiungerlo da remoto.",
        "work-discard": "Scartare un lavoro non committato, riscrivere una cronologia o eliminare un branch non si può annullare.",
        "package-removal": "Rimuovere un pacchetto, o svuotarne la cache, è una rimozione: non viene mai eseguita da qui. Installarne uno attende la tua approvazione.",
        "self-tamper": "Il kit operativo, la CLI che avvia, il suo account e le regole di accesso dell'host si possono leggere, ma non si modificano mai dall'interno di un'attività.",
        "remote-code-or-shell": "Eseguire codice scaricato, aprire una shell o una connessione grezza, o copiare verso un'altra macchina non si fa da un'attività.",
        "privilege": "Questo account non ha accesso root, tranne il riavvio dell'host, scritto esattamente così: `sudo reboot`.",
        "computed-program": "Il programma di questo comando viene calcolato al momento dell'esecuzione (una variabile, una sostituzione, codice passato a eval o a una shell dal suo input): nessuno può vedere in anticipo cosa farebbe. Richiedilo indicando il programma.",
        "cli-refused": "La CLI ha rifiutato questo comando benché fosse stato approvato.",
        "unchecked": "Il controllo di sicurezza dell'host non ha risposto per questo comando, che quindi non viene proposto per l'approvazione.",
        "not-one-line": "Un'approvazione vale per una sola riga: chiedi di nuovo questi comandi, uno per riga.",
        "too-long": "Questo comando è troppo lungo per essere approvato così com'è: chiedilo di nuovo in comandi più brevi.",
    },
    "zh-CN": {
        "host-power-off": "关闭主机后，将无人能够远程将其重新开启。要重启主机，唯一的命令是 `sudo reboot`，并需经你确认。",
        "data-volume-destroy": "删除 Docker 卷会销毁该实例的数据。",
        "container-or-image-destroy": "删除容器、镜像、网络、Swarm 服务或构建缓存都属于删除操作：绝不会从这里执行。停止、启动和重启容器在你确认后仍可执行。",
        "arbitrary-container": "新建容器、特权容器或以 root 运行的容器，等同于完全控制主机。",
        "docker-global-option": "Docker 应以简单形式调用，子命令在前：放在子命令之前的选项会掩盖实际执行的内容，或指向另一个 Docker。",
        "data-write": "销毁或覆盖实例的数据无法撤销：删除行，删除、清空或修改表，覆盖数值。新增一行需经你确认。",
        "filesystem-destroy": "删除操作无法撤销：无论是文件、目录、备份、磁盘内容还是日志历史。",
        "api-delete": "通过服务的 API 执行删除无法撤销：仪表板、静默规则、指标序列、日志流。",
        "network-destroy": "清空或删除主机的防火墙规则、路由、地址、链路或网络连接，或移除其隧道、证书或网络身份，可能使其断网，且无人能再远程访问。",
        "work-discard": "丢弃尚未提交的工作、改写历史或删除分支都无法撤销。",
        "package-removal": "卸载软件包或清空其缓存属于删除操作：绝不会从这里执行。安装软件包需经你确认。",
        "self-tamper": "运维套件、它运行的 CLI、其账户以及主机的访问规则可以读取，但绝不能在任务中被修改。",
        "remote-code-or-shell": "在任务中不能执行下载的代码，也不能打开 shell、建立原始连接或向另一台机器复制文件。",
        "privilege": "此账户没有 root 权限，唯一的例外是重启主机，须原样输入：`sudo reboot`。",
        "computed-program": "这条命令的程序在运行时才算出来（变量、替换、交给 eval 或通过输入交给 shell 的代码）：没有人能事先看清它会做什么。请写明程序名后重新提出。",
        "cli-refused": "该命令虽已获批准，但被 CLI 拒绝。",
        "unchecked": "主机的安全检查未对此命令作出答复，因此不提供批准。",
        "not-one-line": "一次批准只对应一行：请重新提出这些命令，每行一条。",
        "too-long": "此命令过长，无法按原样批准：请将其拆分为更短的命令后重新提出。",
    },
}


def get_refusal_reason(rule: str | None, language: str | None, *, stated: str = "") -> str:
    """Why the host refused a command, in the person's language.

    Args:
        rule: The id of the rule that refused it, as the host names it.
        language: The person's language; the declared one when absent.
        stated: The reason the host itself stated, in technical English.

    Returns:
        The rule's sentence; for a rule this table does not know yet, the
        host's own words; empty when there is neither.
    """
    reasons = REFUSAL_REASONS.get(resolve_language(language), REFUSAL_REASONS["en"])
    return reasons.get(rule or "") or stated.strip()


# ============================================================================
# The late delivery: a run's outcome told after the turn that asked for it.
# ============================================================================
# ``{server}`` is the host's declared name.

LATE_DELIVERY: dict[str, dict[str, str]] = {
    "en": {
        "pending": "The task is still running on **{server}**. Its result will be posted here when it ends.",
        "title": "Server task",
        "succeeded": "The task on **{server}** has finished.",
        "failed": "The task on **{server}** did not complete.",
        "approval": "Waiting for your approval — tell me to run them to approve:",
        "never_approvable": "Not run, and not open to approval as they are:",
    },
    "fr": {
        "pending": "La tâche est toujours en cours sur **{server}**. Son résultat sera publié ici dès qu'elle sera terminée.",
        "title": "Tâche serveur",
        "succeeded": "La tâche sur **{server}** est terminée.",
        "failed": "La tâche sur **{server}** n'a pas abouti.",
        "approval": "En attente de ton accord — demande-moi de les exécuter pour approuver :",
        "never_approvable": "Non exécutées, et non approuvables telles quelles :",
    },
    "de": {
        "pending": "Die Aufgabe läuft noch auf **{server}**. Das Ergebnis wird hier veröffentlicht, sobald sie beendet ist.",
        "title": "Server-Aufgabe",
        "succeeded": "Die Aufgabe auf **{server}** ist abgeschlossen.",
        "failed": "Die Aufgabe auf **{server}** wurde nicht abgeschlossen.",
        "approval": "Warten auf deine Zustimmung — bitte mich, sie auszuführen, um zuzustimmen:",
        "never_approvable": "Nicht ausgeführt und in dieser Form nicht genehmigungsfähig:",
    },
    "es": {
        "pending": "La tarea sigue en curso en **{server}**. Su resultado se publicará aquí cuando termine.",
        "title": "Tarea del servidor",
        "succeeded": "La tarea en **{server}** ha terminado.",
        "failed": "La tarea en **{server}** no se completó.",
        "approval": "A la espera de tu aprobación — pídeme que los ejecute para aprobar:",
        "never_approvable": "No ejecutados, y no aprobables tal cual:",
    },
    "it": {
        "pending": "L'attività è ancora in corso su **{server}**. Il risultato verrà pubblicato qui al termine.",
        "title": "Attività sul server",
        "succeeded": "L'attività su **{server}** è terminata.",
        "failed": "L'attività su **{server}** non è andata a buon fine.",
        "approval": "In attesa della tua approvazione — chiedimi di eseguirli per approvare:",
        "never_approvable": "Non eseguiti, e non approvabili così come sono:",
    },
    "zh-CN": {
        "pending": "**{server}** 上的任务仍在运行。结束后其结果会发布在这里。",
        "title": "服务器任务",
        "succeeded": "**{server}** 上的任务已完成。",
        "failed": "**{server}** 上的任务未能完成。",
        "approval": "等待你的批准——请让我执行它们以表示批准：",
        "never_approvable": "未执行，且无法按原样批准：",
    },
}


def get_late_delivery_phrases(language: str | None) -> dict[str, str]:
    """The late delivery's phrases, in the person's language.

    Args:
        language: The person's language; the declared one when absent.

    Returns:
        The phrases, by key.
    """
    return LATE_DELIVERY.get(resolve_language(language), LATE_DELIVERY["en"])
