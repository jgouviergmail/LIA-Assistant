"""What a person's own device reads from LIA when it is not an answer: statuses and refusals.

External access answers in plain text, in the account's language (D9): a status sentence while a
request runs, waits or fails, and one sentence per refusal code, the code itself travelling in the
``X-LIA-Error`` header. Every sentence exists in the six languages (``zh-CN`` on the backend) and
is read through :func:`external_access_sentence`, the one reader. A parameter (``{seconds}``,
``{url}``, ``{names}``) is filled in by the caller; nothing else is formatted.
"""

from __future__ import annotations

from typing import Final

from src.core.i18n import resolve_language

#: Sentence key → language → sentence.
EXTERNAL_ACCESS_SENTENCES: Final[dict[str, dict[str, str]]] = {
    # --- Statuses -------------------------------------------------------------------------
    "running": {
        "en": "LIA is still working on it. Ask for the rest in a moment.",
        "fr": "LIA y travaille encore. Redemande la suite dans un instant.",
        "de": "LIA arbeitet noch daran. Frag gleich nach dem Rest.",
        "es": "LIA sigue trabajando en ello. Pide el resto dentro de un momento.",
        "it": "LIA ci sta ancora lavorando. Chiedi il seguito tra un momento.",
        "zh-CN": "LIA 仍在处理。请稍后再询问后续结果。",
    },
    "busy": {
        "en": "LIA is busy with another request. Try again in {seconds} seconds.",
        "fr": "LIA traite une autre demande. Réessaie dans {seconds} secondes.",
        "de": "LIA bearbeitet gerade eine andere Anfrage. Versuche es in {seconds} Sekunden erneut.",
        "es": "LIA está atendiendo otra solicitud. Vuelve a intentarlo en {seconds} segundos.",
        "it": "LIA sta gestendo un'altra richiesta. Riprova tra {seconds} secondi.",
        "zh-CN": "LIA 正在处理另一个请求。请在 {seconds} 秒后重试。",
    },
    "confirm_line": {
        "en": "To answer, open LIA: {url}",
        "fr": "Pour répondre, ouvre LIA : {url}",
        "de": "Zum Antworten öffne LIA: {url}",
        "es": "Para responder, abre LIA: {url}",
        "it": "Per rispondere, apri LIA: {url}",
        "zh-CN": "如需回复，请打开 LIA：{url}",
    },
    "question_pending": {
        "en": "A confirmation is waiting for you in LIA.",
        "fr": "Une confirmation t'attend dans LIA.",
        "de": "In LIA wartet eine Bestätigung auf dich.",
        "es": "Una confirmación te espera en LIA.",
        "it": "Una conferma ti aspetta in LIA.",
        "zh-CN": "LIA 中有一项确认在等你。",
    },
    # A key with « concise answers »: the acts waiting, each by its one-line summary.
    "confirm_concise": {
        "en": "To confirm in LIA: {what}",
        "fr": "À confirmer dans LIA : {what}",
        "de": "In LIA zu bestätigen: {what}",
        "es": "Pendiente de confirmar en LIA: {what}",
        "it": "Da confermare in LIA: {what}",
        "zh-CN": "待在 LIA 中确认：{what}",
    },
    "confirm_concise_many": {
        "en": "{count} actions are waiting for your confirmation in LIA.",
        "fr": "{count} actions attendent ta confirmation dans LIA.",
        "de": "{count} Aktionen warten in LIA auf deine Bestätigung.",
        "es": "{count} acciones esperan tu confirmación en LIA.",
        "it": "{count} azioni aspettano la tua conferma in LIA.",
        "zh-CN": "LIA 中有 {count} 项操作等待你确认。",
    },
    "refused": {
        "en": "Your usage limit has been reached: LIA did not run this request.",
        "fr": "Ta limite d'utilisation est atteinte : LIA n'a pas traité cette demande.",
        "de": "Dein Nutzungslimit ist erreicht: LIA hat diese Anfrage nicht bearbeitet.",
        "es": "Has alcanzado tu límite de uso: LIA no ha atendido esta solicitud.",
        "it": "Hai raggiunto il tuo limite di utilizzo: LIA non ha elaborato questa richiesta.",
        "zh-CN": "你的使用额度已用完：LIA 未处理此请求。",
    },
    "failed_interrupted": {
        "en": "The request was stopped before it finished.",
        "fr": "La demande a été interrompue avant la fin.",
        "de": "Die Anfrage wurde vor ihrem Ende unterbrochen.",
        "es": "La solicitud se interrumpió antes de terminar.",
        "it": "La richiesta è stata interrotta prima della fine.",
        "zh-CN": "请求在完成前被中断。",
    },
    "failed_not_started": {
        "en": "The request could not start.",
        "fr": "La demande n'a pas pu démarrer.",
        "de": "Die Anfrage konnte nicht starten.",
        "es": "La solicitud no pudo iniciarse.",
        "it": "La richiesta non è potuta partire.",
        "zh-CN": "请求未能开始。",
    },
    "failed": {
        "en": "LIA could not complete this request.",
        "fr": "LIA n'a pas pu mener cette demande à bien.",
        "de": "LIA konnte diese Anfrage nicht abschließen.",
        "es": "LIA no pudo completar esta solicitud.",
        "it": "LIA non è riuscita a completare questa richiesta.",
        "zh-CN": "LIA 未能完成此请求。",
    },
    "failed_ceiling": {
        "en": "A usage limit stopped this request before LIA could finish it.",
        "fr": "Une limite d'utilisation a arrêté cette demande avant que LIA ne la termine.",
        "de": "Ein Nutzungslimit hat diese Anfrage gestoppt, bevor LIA sie abschließen konnte.",
        "es": "Un límite de uso detuvo esta solicitud antes de que LIA pudiera terminarla.",
        "it": "Un limite di utilizzo ha fermato questa richiesta prima che LIA potesse completarla.",
        "zh-CN": "使用额度在 LIA 完成之前中止了此请求。",
    },
    "unknown": {
        "en": "LIA cannot tell what became of this request.",
        "fr": "LIA ne peut pas dire ce qu'est devenue cette demande.",
        "de": "LIA kann nicht sagen, was aus dieser Anfrage geworden ist.",
        "es": "LIA no puede decir qué ha sido de esta solicitud.",
        "it": "LIA non può dire che fine abbia fatto questa richiesta.",
        "zh-CN": "LIA 无法得知此请求的结果。",
    },
    # --- Refusals, by code ---------------------------------------------------------------
    "external_access_key_refused": {
        "en": "This key is not valid, or it was revoked.",
        "fr": "Cette clé n'est pas valide, ou elle a été révoquée.",
        "de": "Dieser Schlüssel ist ungültig oder wurde widerrufen.",
        "es": "Esta clave no es válida o fue revocada.",
        "it": "Questa chiave non è valida oppure è stata revocata.",
        "zh-CN": "此密钥无效或已被撤销。",
    },
    "external_access_disabled": {
        "en": "External access is turned off in your LIA settings.",
        "fr": "L'accès externe est désactivé dans tes réglages LIA.",
        "de": "Der externe Zugriff ist in deinen LIA-Einstellungen ausgeschaltet.",
        "es": "El acceso externo está desactivado en tus ajustes de LIA.",
        "it": "L'accesso esterno è disattivato nelle tue impostazioni di LIA.",
        "zh-CN": "外部访问已在你的 LIA 设置中关闭。",
    },
    "external_access_capability_closed": {
        "en": "External access is not available on this LIA.",
        "fr": "L'accès externe n'est pas disponible sur ce LIA.",
        "de": "Der externe Zugriff ist auf diesem LIA nicht verfügbar.",
        "es": "El acceso externo no está disponible en este LIA.",
        "it": "L'accesso esterno non è disponibile su questo LIA.",
        "zh-CN": "此 LIA 不提供外部访问。",
    },
    "external_access_rate_limited": {
        "en": "Too many requests. Try again in {seconds} seconds.",
        "fr": "Trop de demandes. Réessaie dans {seconds} secondes.",
        "de": "Zu viele Anfragen. Versuche es in {seconds} Sekunden erneut.",
        "es": "Demasiadas solicitudes. Vuelve a intentarlo en {seconds} segundos.",
        "it": "Troppe richieste. Riprova tra {seconds} secondi.",
        "zh-CN": "请求过多。请在 {seconds} 秒后重试。",
    },
    "external_access_admission_unavailable": {
        "en": "LIA cannot take requests right now. Try again in a minute.",
        "fr": "LIA ne peut pas recevoir de demandes pour le moment. Réessaie dans une minute.",
        "de": "LIA kann gerade keine Anfragen annehmen. Versuche es in einer Minute erneut.",
        "es": "LIA no puede recibir solicitudes ahora mismo. Vuelve a intentarlo en un minuto.",
        "it": "LIA non può ricevere richieste in questo momento. Riprova tra un minuto.",
        "zh-CN": "LIA 暂时无法接收请求。请一分钟后重试。",
    },
    "plain_text_required": {
        "en": "Send the message as plain text (Content-Type: text/plain).",
        "fr": "Envoie le message en texte brut (Content-Type: text/plain).",
        "de": "Sende die Nachricht als Klartext (Content-Type: text/plain).",
        "es": "Envía el mensaje en texto plano (Content-Type: text/plain).",
        "it": "Invia il messaggio in testo semplice (Content-Type: text/plain).",
        "zh-CN": "请以纯文本发送消息（Content-Type: text/plain）。",
    },
    "external_access_request_invalid": {
        "en": "This request is not valid: check the message and the parameters.",
        "fr": "Cette demande n'est pas valide : vérifie le message et les paramètres.",
        "de": "Diese Anfrage ist ungültig: Prüfe die Nachricht und die Parameter.",
        "es": "Esta solicitud no es válida: revisa el mensaje y los parámetros.",
        "it": "Questa richiesta non è valida: controlla il messaggio e i parametri.",
        "zh-CN": "此请求无效：请检查消息和参数。",
    },
    "external_access_unknown_parameter": {
        "en": "This parameter is unknown: {name}.",
        "fr": "Ce paramètre est inconnu : {name}.",
        "de": "Dieser Parameter ist unbekannt: {name}.",
        "es": "Este parámetro es desconocido: {name}.",
        "it": "Questo parametro è sconosciuto: {name}.",
        "zh-CN": "未知参数：{name}。",
    },
    "external_access_body_too_large": {
        "en": "The message is too long.",
        "fr": "Le message est trop long.",
        "de": "Die Nachricht ist zu lang.",
        "es": "El mensaje es demasiado largo.",
        "it": "Il messaggio è troppo lungo.",
        "zh-CN": "消息太长。",
    },
    "external_access_request_unknown": {
        "en": "This request is unknown, or it has expired.",
        "fr": "Cette demande est inconnue, ou elle a expiré.",
        "de": "Diese Anfrage ist unbekannt oder abgelaufen.",
        "es": "Esta solicitud es desconocida o ha caducado.",
        "it": "Questa richiesta è sconosciuta oppure è scaduta.",
        "zh-CN": "此请求不存在或已过期。",
    },
    "idempotency_key_reused": {
        "en": "This Idempotency-Key was already used with another message.",
        "fr": "Cette Idempotency-Key a déjà servi pour un autre message.",
        "de": "Dieser Idempotency-Key wurde bereits für eine andere Nachricht verwendet.",
        "es": "Esta Idempotency-Key ya se usó con otro mensaje.",
        "it": "Questa Idempotency-Key è già stata usata per un altro messaggio.",
        "zh-CN": "此 Idempotency-Key 已用于另一条消息。",
    },
    "request_in_progress": {
        "en": "This request is already being taken into account. Try again in {seconds} seconds.",
        "fr": "Cette demande est déjà en cours de prise en compte. Réessaie dans {seconds} secondes.",
        "de": "Diese Anfrage wird bereits bearbeitet. Versuche es in {seconds} Sekunden erneut.",
        "es": "Esta solicitud ya se está teniendo en cuenta. Vuelve a intentarlo en {seconds} segundos.",
        "it": "Questa richiesta è già in fase di presa in carico. Riprova tra {seconds} secondi.",
        "zh-CN": "此请求已在处理中。请在 {seconds} 秒后重试。",
    },
    "discussion_not_found": {
        "en": "No discussion goes by that name.",
        "fr": "Aucune discussion ne porte ce nom.",
        "de": "Keine Unterhaltung trägt diesen Namen.",
        "es": "Ninguna conversación tiene ese nombre.",
        "it": "Nessuna conversazione ha questo nome.",
        "zh-CN": "没有对话使用此名称。",
    },
    "discussion_ambiguous": {
        "en": "Several discussions go by that name: {names}. Rename one in LIA, or name it by its id.",
        "fr": "Plusieurs discussions portent ce nom : {names}. Renomme-en une dans LIA, ou désigne-la par son identifiant.",
        "de": "Mehrere Unterhaltungen tragen diesen Namen: {names}. Benenne eine in LIA um oder nenne sie über ihre ID.",
        "es": "Varias conversaciones tienen ese nombre: {names}. Cambia el nombre de una en LIA o indícala por su identificador.",
        "it": "Più conversazioni hanno questo nome: {names}. Rinominane una in LIA oppure indicala con il suo identificativo.",
        "zh-CN": "多个对话使用此名称：{names}。请在 LIA 中重命名其中一个，或用其 ID 指定。",
    },
    "discussion_creation_closed": {
        "en": "New discussions cannot be created right now.",
        "fr": "Les nouvelles discussions ne peuvent pas être créées pour le moment.",
        "de": "Neue Unterhaltungen können derzeit nicht erstellt werden.",
        "es": "No se pueden crear conversaciones nuevas en este momento.",
        "it": "Al momento non è possibile creare nuove conversazioni.",
        "zh-CN": "目前无法创建新对话。",
    },
    "discussion_changed": {
        "en": "The discussion changed while the request was on its way. Send it again.",
        "fr": "La discussion a changé pendant l'envoi de la demande. Renvoie-la.",
        "de": "Die Unterhaltung hat sich geändert, während die Anfrage unterwegs war. Sende sie erneut.",
        "es": "La conversación cambió mientras la solicitud estaba en camino. Vuelve a enviarla.",
        "it": "La conversazione è cambiata mentre la richiesta era in viaggio. Inviala di nuovo.",
        "zh-CN": "请求发送途中对话已更改。请重新发送。",
    },
    "error": {
        "en": "LIA could not handle this request.",
        "fr": "LIA n'a pas pu traiter cette demande.",
        "de": "LIA konnte diese Anfrage nicht bearbeiten.",
        "es": "LIA no pudo atender esta solicitud.",
        "it": "LIA non è riuscita a gestire questa richiesta.",
        "zh-CN": "LIA 无法处理此请求。",
    },
}


def external_access_sentence(key: str, language: str | None = None, **params: object) -> str:
    """One sentence a device reads, in the person's language.

    Args:
        key: A key of :data:`EXTERNAL_ACCESS_SENTENCES`.
        language: Any spelling of a language code; the declared language when None.
        **params: The values its placeholders name.

    Returns:
        The sentence.

    Raises:
        KeyError: An unknown key — a sentence nobody wrote is never guessed.
    """
    return EXTERNAL_ACCESS_SENTENCES[key][resolve_language(language)].format(**params)


def has_sentence(key: str) -> bool:
    """Whether a refusal code has a sentence of its own.

    Args:
        key: A refusal code.

    Returns:
        True when :data:`EXTERNAL_ACCESS_SENTENCES` holds it.
    """
    return key in EXTERNAL_ACCESS_SENTENCES
