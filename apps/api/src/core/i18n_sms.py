"""Exact SMS approval copy in the application's six prompt languages."""

SMS_APPROVAL_NOTE = {
    "fr": "Mes SMS : cette confirmation autorise uniquement le changement affiché. Un jeton sera remis une seule fois dans le navigateur d’origine, jamais dans la discussion. Effacement : les exports hébergés sont invalidés ; les copies téléchargées et les discussions antérieures restent indépendantes.",
    "en": "My SMS: this confirmation authorizes only the displayed change. A token is delivered once in the originating browser, never in chat. Erasure invalidates hosted exports; downloaded copies and earlier conversations have separate retention.",
    "de": "Meine SMS: Diese Bestätigung erlaubt nur die angezeigte Änderung. Ein Token wird einmal im ursprünglichen Browser übermittelt, niemals im Chat. Löschen macht gehostete Exporte ungültig; heruntergeladene Kopien und frühere Chats bleiben unabhängig.",
    "es": "Mis SMS: esta confirmación autoriza solo el cambio mostrado. El token se entrega una vez en el navegador original, nunca en el chat. El borrado invalida las exportaciones alojadas; las copias descargadas y los chats anteriores tienen conservación independiente.",
    "it": "I miei SMS: questa conferma autorizza solo la modifica mostrata. Il token viene consegnato una volta nel browser originale, mai nella chat. La cancellazione invalida le esportazioni ospitate; le copie scaricate e le chat precedenti hanno conservazione separata.",
    "zh-CN": "我的短信：此确认仅授权所示更改。令牌仅在原始浏览器中显示一次，绝不进入聊天。删除会使托管导出失效；已下载的副本和以前的聊天独立保留。",
}


SMS_CARD_LABELS: dict[str, dict[str, str]] = {
    "fr": {
        "provided_time": "Heure fournie par le téléphone",
        "more": "Lire la suite dans Mes SMS.",
    },
    "en": {
        "provided_time": "Time supplied by the phone",
        "more": "Read the rest in My SMS.",
    },
    "de": {
        "provided_time": "Vom Telefon angegebene Zeit",
        "more": "Lies den Rest unter Meine SMS.",
    },
    "es": {
        "provided_time": "Hora indicada por el teléfono",
        "more": "Lee el resto en Mis SMS.",
    },
    "it": {
        "provided_time": "Ora fornita dal telefono",
        "more": "Leggi il resto in I miei SMS.",
    },
    "zh-CN": {"provided_time": "手机提供的时间", "more": "在“我的短信”中查看完整内容。"},
}


#: What the settings fold's « Test » hands to the iPhone (spec 2026-11-18, § 5.7): a fixed
#: text, so a test never carries anything of the person's.
SMS_TEST_TEXT: dict[str, str] = {
    "fr": "Test de LIA : si ce SMS est arrivé, l’envoi depuis LIA fonctionne.",
    "en": "LIA test: if this SMS arrived, sending from LIA works.",
    "de": "LIA-Test: Wenn diese SMS angekommen ist, funktioniert das Senden aus LIA.",
    "es": "Prueba de LIA: si este SMS ha llegado, el envío desde LIA funciona.",
    "it": "Test di LIA: se questo SMS è arrivato, l’invio da LIA funziona.",
    "zh-CN": "LIA 测试：如果你收到这条短信，说明从 LIA 发送短信正常。",
}


#: The e-mail proving another address for the iPhone's commands (spec 2026-11-18, § 5.2,
#: amended 2026-11-19). Never code-shaped, so LIA's mail readers read it as ordinary mail; the
#: body names the code and its validity in minutes (``{code}``, ``{minutes}``) and nothing the
#: iPhone obeys.
SMS_DESTINATION_CODE_SUBJECT: dict[str, str] = {
    "fr": "LIA – confirme cette adresse pour l’envoi de tes SMS",
    "en": "LIA – confirm this address for sending your SMS",
    "de": "LIA – bestätige diese Adresse für das Senden deiner SMS",
    "es": "LIA – confirma esta dirección para enviar tus SMS",
    "it": "LIA – conferma questo indirizzo per l’invio dei tuoi SMS",
    "zh-CN": "LIA – 确认此地址用于发送你的短信",
}
SMS_DESTINATION_CODE_BODY: dict[str, str] = {
    "fr": (
        "Ton code : {code}\n\n"
        "Saisis-le dans LIA, Réglages › SMS, dans les {minutes} minutes : les e-mails qui "
        "envoient tes SMS depuis ton iPhone arriveront alors à cette adresse.\n\n"
        "Tu n’as rien demandé ? Ignore ce message : rien ne change."
    ),
    "en": (
        "Your code: {code}\n\n"
        "Type it in LIA, Settings › SMS, within {minutes} minutes: the e-mails that send your "
        "SMS from your iPhone will then arrive at this address.\n\n"
        "Didn’t ask for this? Ignore this message: nothing changes."
    ),
    "de": (
        "Dein Code: {code}\n\n"
        "Gib ihn innerhalb von {minutes} Minuten in LIA unter Einstellungen › SMS ein: Die "
        "E-Mails, die deine SMS von deinem iPhone senden, kommen dann an dieser Adresse an.\n\n"
        "Du hast nichts angefordert? Ignoriere diese Nachricht: Es ändert sich nichts."
    ),
    "es": (
        "Tu código: {code}\n\n"
        "Escríbelo en LIA, Ajustes › SMS, en los próximos {minutes} minutos: los correos que "
        "envían tus SMS desde tu iPhone llegarán entonces a esta dirección.\n\n"
        "¿No lo has pedido? Ignora este mensaje: no cambia nada."
    ),
    "it": (
        "Il tuo codice: {code}\n\n"
        "Inseriscilo in LIA, Impostazioni › SMS, entro {minutes} minuti: le e-mail che inviano "
        "i tuoi SMS dal tuo iPhone arriveranno allora a questo indirizzo.\n\n"
        "Non l’hai chiesto tu? Ignora questo messaggio: non cambia nulla."
    ),
    "zh-CN": (
        "你的验证码：{code}\n\n"
        "请在 {minutes} 分钟内在 LIA 的「设置 › 短信」中输入它：之后，从你的 iPhone "
        "发送短信的邮件将发到这个地址。\n\n"
        "不是你本人请求的？忽略这封邮件即可，什么都不会改变。"
    ),
}


#: The buttons of a received SMS's notification (Task 12): its click opens the message, these
#: two answer it or delete it. A service worker has no translation: they travel with the push.
SMS_NOTICE_ACTIONS: dict[str, dict[str, str]] = {
    "fr": {"reply": "Répondre", "delete": "Supprimer"},
    "en": {"reply": "Reply", "delete": "Delete"},
    "de": {"reply": "Antworten", "delete": "Löschen"},
    "es": {"reply": "Responder", "delete": "Eliminar"},
    "it": {"reply": "Rispondi", "delete": "Elimina"},
    "zh-CN": {"reply": "回复", "delete": "删除"},
}
