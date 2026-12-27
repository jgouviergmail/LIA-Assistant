"""What LIA writes itself in an e-mail from its own mailbox (spec 2026-12-23, §6 to §8).

An answer is a model's; the rest is LIA's own sentence, in the account's language: what a
turn consumed, under the answer. Every sentence exists in the six languages (``zh-CN`` on
the backend) and is read through :func:`lia_mailbox_sentence`, the one reader. A parameter
is filled in by the caller; a count, a cost and a wait are written as the language writes
them (:func:`written_count`, :func:`written_cost`, :func:`written_duration`), the way the
app's own pages do.
"""

from __future__ import annotations

from typing import Final

from src.core.i18n import resolve_language
from src.core.i18n_types import Language

#: Sentence key → language → sentence.
LIA_MAILBOX_SENTENCES: Final[dict[str, dict[Language, str]]] = {
    # What the answer's turn consumed, once it ended: the figures of the chat's own meter.
    "usage_of_turn": {
        "en": (
            "This answer used {tokens_in} input tokens and {tokens_out} output tokens, "
            "for {cost}."
        ),
        "fr": (
            "Cette réponse a consommé {tokens_in} tokens en entrée et {tokens_out} en sortie, "
            "pour {cost}."
        ),
        "de": (
            "Diese Antwort hat {tokens_in} Eingabe-Token und {tokens_out} Ausgabe-Token "
            "verbraucht, für {cost}."
        ),
        "es": (
            "Esta respuesta ha consumido {tokens_in} tokens de entrada y {tokens_out} de "
            "salida, por {cost}."
        ),
        "it": (
            "Questa risposta ha consumato {tokens_in} token in ingresso e {tokens_out} in "
            "uscita, per {cost}."
        ),
        "zh-CN": "本次回复消耗了 {tokens_in} 个输入令牌和 {tokens_out} 个输出令牌，费用为 {cost}。",
    },
    # An e-mail that left before its turn ended (a question, an e-mail a tool sent): what
    # the turn had consumed by then, and why the final figure may differ.
    "usage_at_send": {
        "en": (
            "Consumption of the turn when this was sent: {tokens_in} input tokens, "
            "{tokens_out} output tokens, {cost}. The turn was not over when this e-mail "
            "left: its final total may be higher."
        ),
        "fr": (
            "Consommation du tour à l'envoi : {tokens_in} tokens en entrée, {tokens_out} en "
            "sortie, {cost}. Le tour n'était pas terminé quand cet e-mail est parti : son "
            "total final peut être plus élevé."
        ),
        "de": (
            "Verbrauch des Durchlaufs beim Versand: {tokens_in} Eingabe-Token, {tokens_out} "
            "Ausgabe-Token, {cost}. Der Durchlauf war noch nicht beendet, als diese E-Mail "
            "verschickt wurde: Die Endsumme kann höher sein."
        ),
        "es": (
            "Consumo del turno en el momento del envío: {tokens_in} tokens de entrada, "
            "{tokens_out} de salida, {cost}. El turno no había terminado cuando salió este "
            "correo: su total final puede ser mayor."
        ),
        "it": (
            "Consumo del turno al momento dell'invio: {tokens_in} token in ingresso, "
            "{tokens_out} in uscita, {cost}. Il turno non era terminato quando questa e-mail "
            "è partita: il totale finale può essere più alto."
        ),
        "zh-CN": (
            "发送时本轮的消耗：{tokens_in} 个输入令牌、{tokens_out} 个输出令牌，{cost}。"
            "这封邮件发出时本轮尚未结束：最终总量可能更高。"
        ),
    },
    # A notification, which answers no question: what the run that wrote it consumed, read
    # on the run's own cost row once its accounts are closed.
    "usage_of_message": {
        "en": (
            "This message used {tokens_in} input tokens and {tokens_out} output tokens, "
            "for {cost}."
        ),
        "fr": (
            "Ce message a consommé {tokens_in} tokens en entrée et {tokens_out} en sortie, "
            "pour {cost}."
        ),
        "de": (
            "Diese Nachricht hat {tokens_in} Eingabe-Token und {tokens_out} Ausgabe-Token "
            "verbraucht, für {cost}."
        ),
        "es": (
            "Este mensaje ha consumido {tokens_in} tokens de entrada y {tokens_out} de "
            "salida, por {cost}."
        ),
        "it": (
            "Questo messaggio ha consumato {tokens_in} token in ingresso e {tokens_out} in "
            "uscita, per {cost}."
        ),
        "zh-CN": "本条消息消耗了 {tokens_in} 个输入令牌和 {tokens_out} 个输出令牌，费用为 {cost}。",
    },
    # A notification that left before its run's accounts were closed (a proactive one is
    # delivered first, billed after): the figures held at the sending, and where the final
    # ones are.
    "usage_of_message_at_send": {
        "en": (
            "Consumption when this was sent: {tokens_in} input tokens, {tokens_out} output "
            "tokens, {cost}. The count was not closed when this e-mail left: the final "
            "total, shown in the app, may be higher."
        ),
        "fr": (
            "Consommation à l'envoi : {tokens_in} tokens en entrée, {tokens_out} en sortie, "
            "{cost}. Le décompte n'était pas clos quand cet e-mail est parti : le total "
            "final, visible dans l'application, peut être plus élevé."
        ),
        "de": (
            "Verbrauch beim Versand: {tokens_in} Eingabe-Token, {tokens_out} Ausgabe-Token, "
            "{cost}. Die Abrechnung war noch nicht abgeschlossen, als diese E-Mail "
            "verschickt wurde: Die Endsumme, in der App sichtbar, kann höher sein."
        ),
        "es": (
            "Consumo en el momento del envío: {tokens_in} tokens de entrada, {tokens_out} de "
            "salida, {cost}. El recuento no estaba cerrado cuando salió este correo: el "
            "total final, visible en la aplicación, puede ser mayor."
        ),
        "it": (
            "Consumo al momento dell'invio: {tokens_in} token in ingresso, {tokens_out} in "
            "uscita, {cost}. Il conteggio non era chiuso quando questa e-mail è partita: il "
            "totale finale, visibile nell'app, può essere più alto."
        ),
        "zh-CN": (
            "发送时的消耗：{tokens_in} 个输入令牌、{tokens_out} 个输出令牌，{cost}。"
            "这封邮件发出时统计尚未结束：最终总量可在应用中查看，可能更高。"
        ),
    },
    # Under a question LIA asks by e-mail: how it is answered, and how long it waits — the
    # engine keeps a pending question that long, and an answer that comes after confirms
    # nothing. « About »: the reply still has to reach the mailbox and be read there.
    "answer_by_reply": {
        "en": (
            "To answer, reply to this e-mail. The question waits about {wait}: after that, "
            "nothing is done."
        ),
        "fr": (
            "Pour répondre, réponds à cet e-mail. La question attend environ {wait} : "
            "passé ce délai, rien n'est fait."
        ),
        "de": (
            "Um zu antworten, antworte auf diese E-Mail. Die Frage wartet etwa {wait}: "
            "Danach wird nichts ausgeführt."
        ),
        "es": (
            "Para responder, contesta a este correo. La pregunta espera aproximadamente "
            "{wait}: pasado ese plazo, no se hace nada."
        ),
        "it": (
            "Per rispondere, rispondi a questa e-mail. La domanda aspetta circa {wait}: "
            "trascorso questo tempo, non viene fatto nulla."
        ),
        "zh-CN": "如需回答，请直接回复这封邮件。这个问题大约等待 {wait}：超时后不会执行任何操作。",
    },
    # Above the answer to an e-mail that replied to a question which no longer waited (its
    # wait was over, or it was answered meanwhile): the reply confirmed nothing, and the
    # person is told before anything else why what follows is no confirmation.
    "question_no_longer_waited": {
        "en": (
            "The question you are replying to was no longer waiting for an answer: your "
            "e-mail was read as a new message."
        ),
        "fr": (
            "La question à laquelle tu réponds n'attendait plus de réponse : ton e-mail a été "
            "lu comme un nouveau message."
        ),
        "de": (
            "Die Frage, auf die du antwortest, wartete nicht mehr auf eine Antwort: Deine "
            "E-Mail wurde als neue Nachricht gelesen."
        ),
        "es": (
            "La pregunta a la que respondes ya no esperaba respuesta: tu correo se ha leído "
            "como un mensaje nuevo."
        ),
        "it": (
            "La domanda a cui rispondi non aspettava più una risposta: la tua e-mail è stata "
            "letta come un nuovo messaggio."
        ),
        "zh-CN": "你回复的那个问题已不再等待回答：这封邮件已作为一条新消息处理。",
    },
    # --- What LIA says when it does not answer a message ------------------------------------
    "notice_quota": {
        "en": "Your usage limit has been reached: LIA did not answer this message.",
        "fr": "Ta limite d'utilisation est atteinte : LIA n'a pas répondu à ce message.",
        "de": "Dein Nutzungslimit ist erreicht: LIA hat diese Nachricht nicht beantwortet.",
        "es": "Has alcanzado tu límite de uso: LIA no ha respondido a este mensaje.",
        "it": "Hai raggiunto il tuo limite di utilizzo: LIA non ha risposto a questo messaggio.",
        "zh-CN": "你的使用额度已用完：LIA 没有回复这封邮件。",
    },
    "notice_question_waiting": {
        "en": (
            "LIA is waiting for your answer to a question: reply to the e-mail that asks "
            "it, or answer it in the app. This message was not handled."
        ),
        "fr": (
            "LIA attend ta réponse à une question : réponds à l'e-mail qui la pose, ou "
            "réponds-y dans l'application. Ce message n'a pas été traité."
        ),
        "de": (
            "LIA wartet auf deine Antwort auf eine Frage: Antworte auf die E-Mail, die sie "
            "stellt, oder beantworte sie in der App. Diese Nachricht wurde nicht bearbeitet."
        ),
        "es": (
            "LIA espera tu respuesta a una pregunta: contesta al correo que la plantea o "
            "respóndela en la aplicación. Este mensaje no se ha tratado."
        ),
        "it": (
            "LIA aspetta la tua risposta a una domanda: rispondi all'e-mail che la pone, "
            "oppure rispondi nell'app. Questo messaggio non è stato trattato."
        ),
        "zh-CN": (
            "LIA 正在等你回答一个问题：请回复提出该问题的邮件，或在应用中回答。这封邮件未被处理。"
        ),
    },
    "notice_failed": {
        "en": "LIA could not answer this message. You can send it again.",
        "fr": "LIA n'a pas pu répondre à ce message. Tu peux le renvoyer.",
        "de": "LIA konnte diese Nachricht nicht beantworten. Du kannst sie erneut senden.",
        "es": "LIA no ha podido responder a este mensaje. Puedes volver a enviarlo.",
        "it": "LIA non è riuscito a rispondere a questo messaggio. Puoi inviarlo di nuovo.",
        "zh-CN": "LIA 未能回复这封邮件。你可以重新发送。",
    },
    "notice_interrupted": {
        "en": (
            "LIA was interrupted while answering this message and will not pick it up "
            "again by itself: what it had begun may or may not have been done. Send it "
            "again if you still need it."
        ),
        "fr": (
            "LIA a été interrompu pendant qu'il répondait à ce message et ne le reprendra "
            "pas de lui-même : ce qu'il avait commencé a pu être fait, ou non. Renvoie-le "
            "si tu en as encore besoin."
        ),
        "de": (
            "LIA wurde beim Beantworten dieser Nachricht unterbrochen und nimmt sie nicht "
            "von selbst wieder auf: Was begonnen wurde, ist vielleicht erledigt, vielleicht "
            "nicht. Sende sie erneut, falls du sie noch brauchst."
        ),
        "es": (
            "LIA fue interrumpido mientras respondía a este mensaje y no lo retomará por sí "
            "mismo: lo que había empezado puede haberse hecho o no. Vuelve a enviarlo si "
            "todavía lo necesitas."
        ),
        "it": (
            "LIA è stato interrotto mentre rispondeva a questo messaggio e non lo riprenderà "
            "da solo: ciò che aveva iniziato può essere stato fatto oppure no. Invialo di "
            "nuovo se ti serve ancora."
        ),
        "zh-CN": (
            "LIA 在回复这封邮件时被中断，不会自行继续：已开始的操作可能已完成，也可能没有。"
            "如仍需要，请重新发送。"
        ),
    },
    "notice_too_long": {
        "en": (
            "This message is longer than {max} characters: LIA did not read it. Send a "
            "shorter one."
        ),
        "fr": "Ce message dépasse {max} caractères : LIA ne l'a pas lu. Envoies-en un plus court.",
        "de": (
            "Diese Nachricht ist länger als {max} Zeichen: LIA hat sie nicht gelesen. "
            "Sende eine kürzere."
        ),
        "es": (
            "Este mensaje supera los {max} caracteres: LIA no lo ha leído. Envía uno más " "corto."
        ),
        "it": (
            "Questo messaggio supera i {max} caratteri: LIA non l'ha letto. Inviane uno "
            "più breve."
        ),
        "zh-CN": "这封邮件超过 {max} 个字符：LIA 没有阅读。请发送较短的内容。",
    },
    "notice_nothing_said": {
        "en": "LIA found nothing to read in this message: write your request in its text.",
        "fr": "LIA n'a rien trouvé à lire dans ce message : écris ta demande dans son texte.",
        "de": (
            "LIA hat in dieser Nachricht nichts zu lesen gefunden: Schreibe dein Anliegen "
            "in den Text."
        ),
        "es": (
            "LIA no ha encontrado nada que leer en este mensaje: escribe tu petición en "
            "el texto."
        ),
        "it": (
            "LIA non ha trovato nulla da leggere in questo messaggio: scrivi la tua "
            "richiesta nel testo."
        ),
        "zh-CN": "LIA 在这封邮件中没有找到可读的内容：请把你的请求写在正文里。",
    },
    "notice_hourly_cap": {
        "en": (
            "LIA answers at most {count} e-mails an hour: your next messages wait and "
            "will be answered within the hour."
        ),
        "fr": (
            "LIA répond à {count} e-mails par heure au plus : tes messages suivants "
            "attendent et recevront leur réponse dans l'heure."
        ),
        "de": (
            "LIA beantwortet höchstens {count} E-Mails pro Stunde: Deine nächsten "
            "Nachrichten warten und werden innerhalb einer Stunde beantwortet."
        ),
        "es": (
            "LIA responde como máximo a {count} correos por hora: tus siguientes mensajes "
            "esperan y recibirán su respuesta en menos de una hora."
        ),
        "it": (
            "LIA risponde al massimo a {count} e-mail all'ora: i tuoi prossimi messaggi "
            "aspettano e riceveranno risposta entro un'ora."
        ),
        "zh-CN": "LIA 每小时最多回复 {count} 封邮件：你接下来的邮件会等待，并在一小时内得到回复。",
    },
    # Why the files of an e-mail were not received (the channels' ``FileRefusal`` values):
    # all or nothing, so the e-mail itself was not handled.
    "notice_files_unavailable": {
        "en": (
            "LIA cannot receive files at the moment: this message was not handled. Send it "
            "again without them, saying in a few words what they contain."
        ),
        "fr": (
            "LIA ne peut pas recevoir de fichiers pour l'instant : ce message n'a pas été "
            "traité. Renvoie-le sans eux, en disant en quelques mots ce qu'ils contiennent."
        ),
        "de": (
            "LIA kann im Moment keine Dateien empfangen: Diese Nachricht wurde nicht "
            "bearbeitet. Sende sie ohne Dateien erneut und sag in ein paar Worten, was sie "
            "enthalten."
        ),
        "es": (
            "LIA no puede recibir archivos por ahora: este mensaje no se ha tratado. Vuelve "
            "a enviarlo sin ellos, diciendo en pocas palabras lo que contienen."
        ),
        "it": (
            "LIA non può ricevere file per il momento: questo messaggio non è stato "
            "trattato. Invialo di nuovo senza file, dicendo in poche parole che cosa "
            "contengono."
        ),
        "zh-CN": "LIA 目前无法接收文件：这封邮件未被处理。请去掉附件后重新发送，并用几句话说明附件的内容。",
    },
    "notice_files_too_many": {
        "en": (
            "This message carries more than {limit} files: LIA did not handle it. Send at "
            "most {limit} at a time."
        ),
        "fr": (
            "Ce message porte plus de {limit} fichiers : LIA ne l'a pas traité. Joins-en "
            "{limit} au plus à la fois."
        ),
        "de": (
            "Diese Nachricht enthält mehr als {limit} Dateien: LIA hat sie nicht bearbeitet. "
            "Sende höchstens {limit} auf einmal."
        ),
        "es": (
            "Este mensaje lleva más de {limit} archivos: LIA no lo ha tratado. Envía como "
            "máximo {limit} a la vez."
        ),
        "it": (
            "Questo messaggio contiene più di {limit} file: LIA non l'ha trattato. Inviane "
            "al massimo {limit} alla volta."
        ),
        "zh-CN": "这封邮件带有超过 {limit} 个文件：LIA 没有处理。一次最多发送 {limit} 个。",
    },
    "notice_files_too_large": {
        "en": "A file of this message is too large for LIA: the message was not handled.",
        "fr": "Un fichier de ce message est trop lourd pour LIA : le message n'a pas été traité.",
        "de": (
            "Eine Datei dieser Nachricht ist zu groß für LIA: Die Nachricht wurde nicht "
            "bearbeitet."
        ),
        "es": "Un archivo de este mensaje es demasiado grande para LIA: el mensaje no se ha tratado.",
        "it": "Un file di questo messaggio è troppo grande per LIA: il messaggio non è stato trattato.",
        "zh-CN": "这封邮件中有一个文件对 LIA 来说太大：邮件未被处理。",
    },
    "notice_files_refused_type": {
        "en": "LIA cannot read the type of a file of this message: the message was not handled.",
        "fr": (
            "LIA ne sait pas lire le type d'un fichier de ce message : le message n'a pas "
            "été traité."
        ),
        "de": (
            "LIA kann den Typ einer Datei dieser Nachricht nicht lesen: Die Nachricht wurde "
            "nicht bearbeitet."
        ),
        "es": (
            "LIA no sabe leer el tipo de un archivo de este mensaje: el mensaje no se ha "
            "tratado."
        ),
        "it": (
            "LIA non sa leggere il tipo di un file di questo messaggio: il messaggio non è "
            "stato trattato."
        ),
        "zh-CN": "LIA 无法读取这封邮件中某个文件的类型：邮件未被处理。",
    },
    "notice_files_unreadable": {
        "en": (
            "LIA could not fetch a file of this message: it was not handled. Send it again "
            "in a moment."
        ),
        "fr": (
            "LIA n'a pas pu récupérer un fichier de ce message : il n'a pas été traité. "
            "Renvoie-le dans un instant."
        ),
        "de": (
            "LIA konnte eine Datei dieser Nachricht nicht abrufen: Sie wurde nicht "
            "bearbeitet. Sende sie gleich noch einmal."
        ),
        "es": (
            "LIA no ha podido obtener un archivo de este mensaje: no se ha tratado. Vuelve "
            "a enviarlo en un momento."
        ),
        "it": (
            "LIA non ha potuto recuperare un file di questo messaggio: non è stato "
            "trattato. Invialo di nuovo tra un attimo."
        ),
        "zh-CN": "LIA 未能获取这封邮件中的一个文件：邮件未被处理。请稍后重新发送。",
    },
    # What a turn made that its e-mail cannot carry: named, with where it is.
    "files_left_in_app": {
        "en": "Too large for an e-mail, to be found in the app: {names}.",
        "fr": "Trop lourd pour un e-mail, à retrouver dans l'application : {names}.",
        "de": "Zu groß für eine E-Mail, in der App zu finden: {names}.",
        "es": "Demasiado grande para un correo, disponible en la aplicación: {names}.",
        "it": "Troppo grande per un'e-mail, disponibile nell'app: {names}.",
        "zh-CN": "因太大无法通过邮件发送，可在应用中查看：{names}。",
    },
}

#: What separates a count's thousands, and its whole part from its decimals: never a
#: space a narrow screen may end its line at.
_THOUSANDS: Final[dict[Language, str]] = {
    "en": ",",
    "fr": "\u00a0",
    "de": ".",
    "es": ".",
    "it": ".",
    "zh-CN": ",",
}
_DECIMAL: Final[dict[Language, str]] = {
    "en": ".",
    "fr": ",",
    "de": ",",
    "es": ",",
    "it": ",",
    "zh-CN": ".",
}
#: Where the euro sign stands beside an amount.
_EUROS: Final[dict[Language, str]] = {
    "en": "€{amount}",
    "fr": "{amount}\u00a0€",
    "de": "{amount}\u00a0€",
    "es": "{amount}\u00a0€",
    "it": "{amount}\u00a0€",
    "zh-CN": "€{amount}",
}
#: A turn's cost is cents of a cent: four decimals, as the chat's meter writes it.
_COST_DECIMALS: Final = 4
#: A wait's units, one then several.
_HOURS: Final[dict[Language, tuple[str, str]]] = {
    "en": ("hour", "hours"),
    "fr": ("heure", "heures"),
    "de": ("Stunde", "Stunden"),
    "es": ("hora", "horas"),
    "it": ("ora", "ore"),
    "zh-CN": ("小时", "小时"),
}
_MINUTES: Final[dict[Language, tuple[str, str]]] = {
    "en": ("minute", "minutes"),
    "fr": ("minute", "minutes"),
    "de": ("Minute", "Minuten"),
    "es": ("minuto", "minutos"),
    "it": ("minuto", "minuti"),
    "zh-CN": ("分钟", "分钟"),
}
_SECONDS: Final[dict[Language, tuple[str, str]]] = {
    "en": ("second", "seconds"),
    "fr": ("seconde", "secondes"),
    "de": ("Sekunde", "Sekunden"),
    "es": ("segundo", "segundos"),
    "it": ("secondo", "secondi"),
    "zh-CN": ("秒", "秒"),
}
_SECONDS_PER_MINUTE: Final = 60
_SECONDS_PER_HOUR: Final = 3_600


def lia_mailbox_sentence(key: str, language: str | None = None, **params: object) -> str:
    """One sentence LIA writes in an e-mail, in the person's language.

    Args:
        key: A key of :data:`LIA_MAILBOX_SENTENCES`.
        language: Any spelling of a language code; the declared language when None.
        **params: The values its placeholders name.

    Returns:
        The sentence.

    Raises:
        KeyError: An unknown key — a sentence nobody wrote is never guessed.
    """
    return LIA_MAILBOX_SENTENCES[key][resolve_language(language)].format(**params)


def written_count(value: int, language: str | None = None) -> str:
    """A whole count as the language writes it (« 12 345 », « 12,345 », « 12.345 »).

    Args:
        value: The count.
        language: Any spelling of a language code; the declared language when None.

    Returns:
        The count, its thousands separated.
    """
    return f"{value:,}".replace(",", _THOUSANDS[resolve_language(language)])


def written_cost(euros: float, language: str | None = None) -> str:
    """An amount in euros as the language writes it, to four decimals (« 0,0042 € »).

    Args:
        euros: The amount.
        language: Any spelling of a language code; the declared language when None.

    Returns:
        The amount with its sign.
    """
    lang = resolve_language(language)
    whole, _, decimals = f"{euros:,.{_COST_DECIMALS}f}".partition(".")
    amount = f"{whole.replace(',', _THOUSANDS[lang])}{_DECIMAL[lang]}{decimals}"
    return _EUROS[lang].format(amount=amount)


def written_duration(seconds: int, language: str | None = None) -> str:
    """A wait as the language writes it, in the largest unit that says it whole.

    Whole hours are hours (« 2 heures »); anything else from a minute up is minutes, what is
    left of a minute dropped — a wait is never written longer than it is —; under a minute,
    seconds.

    Args:
        seconds: The wait, positive.
        language: Any spelling of a language code; the declared language when None.

    Returns:
        The count and its unit.

    Raises:
        ValueError: A wait of nothing, or of less.
    """
    if seconds <= 0:
        raise ValueError("a wait is a positive number of seconds")
    lang = resolve_language(language)
    if seconds % _SECONDS_PER_HOUR == 0:
        count, units = seconds // _SECONDS_PER_HOUR, _HOURS[lang]
    elif seconds >= _SECONDS_PER_MINUTE:
        count, units = seconds // _SECONDS_PER_MINUTE, _MINUTES[lang]
    else:
        count, units = seconds, _SECONDS[lang]
    one, several = units
    return f"{written_count(count, lang)} {one if count == 1 else several}"
