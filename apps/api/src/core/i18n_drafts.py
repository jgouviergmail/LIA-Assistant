"""
Internationalized draft execution messages.

Provides centralized translations for draft success and cancellation messages.
Used by DraftExecutionResult to display localized messages.

Supported languages: fr, en, es, de, it, zh-CN
"""

import re

from src.core.i18n import resolve_language
from src.core.i18n_application import (
    APPLICATION_DRAFT_COPY,
    APPLICATION_FIELD_LABELS,
    APPLICATION_LOCATION_CLEAR,
    APPLICATION_UNAVAILABLE,
)
from src.core.i18n_application_cards import (
    APPLICATION_CANCEL_WORDS,
    APPLICATION_CARD_TITLES,
    APPLICATION_CARD_WORDS,
    CARD_LANGUAGE_KEY,
    card_cancel_key,
    card_summary_key,
)
from src.core.i18n_habit_settings import HABIT_SETTINGS_COPY
from src.core.i18n_journal_settings import JOURNAL_SETTINGS_COPY
from src.core.i18n_peer_preferences import PEER_PREFERENCES_COPY
from src.core.i18n_psyche_settings import PSYCHE_SETTINGS_COPY
from src.core.i18n_types import Language
from src.core.text_clip import ELLIPSIS, one_line, spell_unseen

# ============================================================================
# SUCCESS MESSAGES
# ============================================================================
# Messages displayed when a draft action is successfully executed.
# Keys correspond to DraftType enum values in drafts/models.py
# Some messages use {name}, {summary}, or {title} placeholders for dynamic content.

DRAFT_SUCCESS_MESSAGES: dict[Language, dict[str, str]] = {
    "fr": {
        "email": "Envoyé avec succès",
        "email_reply": "Réponse envoyée avec succès",
        "email_forward": "Transféré avec succès",
        "mailbox_draft_send": "Brouillon envoyé avec succès",
        "browser_commitment": "Formulaire envoyé",
        "browser_takeover": "Page rendue à LIA",
        "browser_sign_in": "Connexion faite avec ton accès gardé",
        "email_delete": "Supprimé avec succès",
        "event": "'{summary}' créé avec succès",
        "event_update": "'{summary}' modifié avec succès",
        "event_delete": "Supprimé avec succès",
        "event_answer": "Réponse envoyée à l'organisateur",
        "file_share": "Partage envoyé",
        "contact": "'{name}' créé avec succès",
        "contact_update": "'{name}' modifié avec succès",
        "contact_delete": "Supprimé avec succès",
        "task": "'{title}' créée avec succès",
        "task_update": "'{title}' modifiée avec succès",
        "task_delete": "Supprimée avec succès",
        "file_delete": "Supprimé avec succès",
        "label_delete": "Label supprimé avec succès",
        "email_filter_delete": "Filtre supprimé avec succès",
        "reminder_delete": "Rappel '{content}' supprimé",
        "ticket_delete": "Ticket '{title}' supprimé",
        "sms": "SMS remis à ton iPhone pour **{name}**.",
        "phone_call": "J'appelle **{name}** maintenant, je te fais un retour dès que j'ai la réponse.",
        "_default": "Action exécutée avec succès",
    },
    "en": {
        "email": "Sent successfully",
        "email_reply": "Reply sent successfully",
        "email_forward": "Forwarded successfully",
        "mailbox_draft_send": "Draft sent successfully",
        "browser_commitment": "Form sent",
        "browser_takeover": "Page handed back to LIA",
        "browser_sign_in": "Signed in with your kept login",
        "email_delete": "Deleted successfully",
        "event": "'{summary}' created successfully",
        "event_update": "'{summary}' updated successfully",
        "event_delete": "Deleted successfully",
        "event_answer": "Answer sent to the organiser",
        "file_share": "Shared",
        "contact": "'{name}' created successfully",
        "contact_update": "'{name}' updated successfully",
        "contact_delete": "Deleted successfully",
        "task": "'{title}' created successfully",
        "task_update": "'{title}' updated successfully",
        "task_delete": "Deleted successfully",
        "file_delete": "Deleted successfully",
        "label_delete": "Label deleted successfully",
        "email_filter_delete": "Filter deleted successfully",
        "reminder_delete": "Reminder '{content}' deleted",
        "ticket_delete": "Ticket '{title}' deleted",
        "sms": "SMS handed to your iPhone for **{name}**.",
        "phone_call": "I'm calling **{name}** now — I'll get back to you as soon as I have an answer.",
        "_default": "Action completed successfully",
    },
    "es": {
        "email": "Enviado con éxito",
        "email_reply": "Respuesta enviada con éxito",
        "email_forward": "Reenviado con éxito",
        "mailbox_draft_send": "Borrador enviado con éxito",
        "browser_commitment": "Formulario enviado",
        "browser_takeover": "Página devuelta a LIA",
        "browser_sign_in": "Sesión iniciada con tu acceso guardado",
        "email_delete": "Eliminado con éxito",
        "event": "'{summary}' creado con éxito",
        "event_update": "'{summary}' actualizado con éxito",
        "event_delete": "Eliminado con éxito",
        "event_answer": "Respuesta enviada al organizador",
        "file_share": "Compartido",
        "contact": "'{name}' creado con éxito",
        "contact_update": "'{name}' actualizado con éxito",
        "contact_delete": "Eliminado con éxito",
        "task": "'{title}' creada con éxito",
        "task_update": "'{title}' actualizada con éxito",
        "task_delete": "Eliminada con éxito",
        "file_delete": "Eliminado con éxito",
        "label_delete": "Etiqueta eliminada con éxito",
        "email_filter_delete": "Filtro eliminado con éxito",
        "reminder_delete": "Recordatorio '{content}' eliminado",
        "ticket_delete": "Ticket '{title}' eliminado",
        "sms": "SMS entregado a tu iPhone para **{name}**.",
        "phone_call": "Estoy llamando a **{name}** ahora; te aviso en cuanto tenga una respuesta.",
        "_default": "Acción ejecutada con éxito",
    },
    "de": {
        "email": "Erfolgreich gesendet",
        "email_reply": "Antwort erfolgreich gesendet",
        "email_forward": "Erfolgreich weitergeleitet",
        "mailbox_draft_send": "Entwurf erfolgreich gesendet",
        "browser_commitment": "Formular gesendet",
        "browser_takeover": "Seite an LIA zurückgegeben",
        "browser_sign_in": "Mit deinem aufbewahrten Zugang angemeldet",
        "email_delete": "Erfolgreich gelöscht",
        "event": "'{summary}' erfolgreich erstellt",
        "event_update": "'{summary}' erfolgreich aktualisiert",
        "event_delete": "Erfolgreich gelöscht",
        "event_answer": "Antwort an den Organisator gesendet",
        "file_share": "Geteilt",
        "contact": "'{name}' erfolgreich erstellt",
        "contact_update": "'{name}' erfolgreich aktualisiert",
        "contact_delete": "Erfolgreich gelöscht",
        "task": "'{title}' erfolgreich erstellt",
        "task_update": "'{title}' erfolgreich aktualisiert",
        "task_delete": "Erfolgreich gelöscht",
        "file_delete": "Erfolgreich gelöscht",
        "label_delete": "Label erfolgreich gelöscht",
        "email_filter_delete": "Filter erfolgreich gelöscht",
        "reminder_delete": "Erinnerung '{content}' gelöscht",
        "ticket_delete": "Ticket '{title}' gelöscht",
        "sms": "SMS für **{name}** an dein iPhone übergeben.",
        "phone_call": "Ich rufe **{name}** jetzt an und melde mich, sobald ich eine Antwort habe.",
        "_default": "Aktion erfolgreich ausgeführt",
    },
    "it": {
        "email": "Inviata con successo",
        "email_reply": "Risposta inviata con successo",
        "email_forward": "Inoltrata con successo",
        "mailbox_draft_send": "Bozza inviata con successo",
        "browser_commitment": "Modulo inviato",
        "browser_takeover": "Pagina restituita a LIA",
        "browser_sign_in": "Connessione eseguita con il tuo accesso conservato",
        "email_delete": "Eliminata con successo",
        "event": "'{summary}' creato con successo",
        "event_update": "'{summary}' aggiornato con successo",
        "event_delete": "Eliminato con successo",
        "event_answer": "Risposta inviata all'organizzatore",
        "file_share": "Condiviso",
        "contact": "'{name}' creato con successo",
        "contact_update": "'{name}' aggiornato con successo",
        "contact_delete": "Eliminato con successo",
        "task": "'{title}' creata con successo",
        "task_update": "'{title}' aggiornata con successo",
        "task_delete": "Eliminata con successo",
        "file_delete": "Eliminato con successo",
        "label_delete": "Etichetta eliminata con successo",
        "email_filter_delete": "Filtro eliminato con successo",
        "reminder_delete": "Promemoria '{content}' eliminato",
        "ticket_delete": "Ticket '{title}' eliminato",
        "sms": "SMS consegnato al tuo iPhone per **{name}**.",
        "phone_call": "Sto chiamando **{name}** adesso; ti aggiorno appena ho una risposta.",
        "_default": "Azione eseguita con successo",
    },
    "zh-CN": {
        "email": "发送成功",
        "email_reply": "回复发送成功",
        "email_forward": "转发成功",
        "mailbox_draft_send": "草稿已成功发送",
        "browser_commitment": "表单已提交",
        "browser_takeover": "页面已交还给 LIA",
        "browser_sign_in": "已使用你保存的登录信息登录",
        "email_delete": "删除成功",
        "event": "'{summary}' 创建成功",
        "event_update": "'{summary}' 更新成功",
        "event_delete": "删除成功",
        "event_answer": "回复已发送给组织者",
        "file_share": "已共享",
        "contact": "'{name}' 创建成功",
        "contact_update": "'{name}' 更新成功",
        "contact_delete": "删除成功",
        "task": "'{title}' 创建成功",
        "task_update": "'{title}' 更新成功",
        "task_delete": "删除成功",
        "file_delete": "删除成功",
        "label_delete": "标签删除成功",
        "email_filter_delete": "过滤器删除成功",
        "reminder_delete": "提醒 '{content}' 已删除",
        "ticket_delete": "工单 '{title}' 已删除",
        "sms": "已将发给 **{name}** 的短信交给你的 iPhone。",
        "phone_call": "我正在拨打 **{name}**，一有答复我就告诉你。",
        "_default": "操作成功完成",
    },
}

# ============================================================================
# CONCISE OUTCOMES
# ============================================================================
# What became of an act, in one word, for a device whose key asks for concise
# answers (external access, ADR-420): the word heads the act's one-line summary,
# joined by the reader's punctuation (``label_separator``). Keyed by the statuses
# a result is marked with (``drafts/result_renderer._STATUS_MARKS``, import-checked).

DRAFT_CONCISE_OUTCOMES: dict[Language, dict[str, str]] = {
    "fr": {
        "success": "Fait",
        "error": "Échec",
        "cancelled": "Annulé",
        "waiting": "En attente",
        "partial_error": "Fait en partie",
    },
    "en": {
        "success": "Done",
        "error": "Failed",
        "cancelled": "Cancelled",
        "waiting": "Waiting",
        "partial_error": "Partly done",
    },
    "es": {
        "success": "Hecho",
        "error": "Error",
        "cancelled": "Cancelado",
        "waiting": "En espera",
        "partial_error": "Hecho en parte",
    },
    "de": {
        "success": "Erledigt",
        "error": "Fehlgeschlagen",
        "cancelled": "Abgebrochen",
        "waiting": "Ausstehend",
        "partial_error": "Teilweise erledigt",
    },
    "it": {
        "success": "Fatto",
        "error": "Errore",
        "cancelled": "Annullato",
        "waiting": "In attesa",
        "partial_error": "Fatto in parte",
    },
    "zh-CN": {
        "success": "已完成",
        "error": "失败",
        "cancelled": "已取消",
        "waiting": "等待中",
        "partial_error": "部分完成",
    },
}

# ============================================================================
# CANCEL MESSAGES
# ============================================================================
# Messages displayed when a draft action is cancelled by the user.

DRAFT_CANCEL_MESSAGES: dict[Language, dict[str, str]] = {
    "fr": {
        "email": "Envoi annulé",
        "email_reply": "Réponse annulée",
        "email_forward": "Transfert annulé",
        "mailbox_draft_send": "Envoi du brouillon annulé",
        "browser_commitment": "Envoi du formulaire annulé",
        "browser_takeover": "Prise en main abandonnée",
        "browser_sign_in": "Connexion annulée",
        "email_delete": "Suppression annulée",
        "event": "Création annulée",
        "event_update": "Modification annulée",
        "event_delete": "Suppression annulée",
        "event_answer": "Réponse annulée",
        "file_share": "Partage annulé",
        "contact": "Création annulée",
        "contact_update": "Modification annulée",
        "contact_delete": "Suppression annulée",
        "task": "Création annulée",
        "task_update": "Modification annulée",
        "task_delete": "Suppression annulée",
        "file_delete": "Suppression annulée",
        "label_delete": "Suppression annulée",
        "email_filter_delete": "Suppression annulée",
        "reminder_delete": "Suppression annulée",
        "ticket_delete": "Suppression annulée",
        "sms": "SMS annulé",
        "phone_call": "Appel annulé",
        "_default": "Action annulée",
    },
    "en": {
        "email": "Sending cancelled",
        "email_reply": "Reply cancelled",
        "email_forward": "Forwarding cancelled",
        "mailbox_draft_send": "Sending the draft cancelled",
        "browser_commitment": "Sending the form cancelled",
        "browser_takeover": "Takeover declined",
        "browser_sign_in": "Sign-in cancelled",
        "email_delete": "Deletion cancelled",
        "event": "Creation cancelled",
        "event_update": "Modification cancelled",
        "event_delete": "Deletion cancelled",
        "event_answer": "Answer cancelled",
        "file_share": "Sharing cancelled",
        "contact": "Creation cancelled",
        "contact_update": "Modification cancelled",
        "contact_delete": "Deletion cancelled",
        "task": "Creation cancelled",
        "task_update": "Modification cancelled",
        "task_delete": "Deletion cancelled",
        "file_delete": "Deletion cancelled",
        "label_delete": "Deletion cancelled",
        "email_filter_delete": "Deletion cancelled",
        "reminder_delete": "Deletion cancelled",
        "ticket_delete": "Deletion cancelled",
        "sms": "SMS cancelled",
        "phone_call": "Call cancelled",
        "_default": "Action cancelled",
    },
    "es": {
        "email": "Envío cancelado",
        "email_reply": "Respuesta cancelada",
        "email_forward": "Reenvío cancelado",
        "mailbox_draft_send": "Envío del borrador cancelado",
        "browser_commitment": "Envío del formulario cancelado",
        "browser_takeover": "Toma de control rechazada",
        "browser_sign_in": "Inicio de sesión cancelado",
        "email_delete": "Eliminación cancelada",
        "event": "Creación cancelada",
        "event_update": "Modificación cancelada",
        "event_delete": "Eliminación cancelada",
        "event_answer": "Respuesta cancelada",
        "file_share": "Uso compartido cancelado",
        "contact": "Creación cancelada",
        "contact_update": "Modificación cancelada",
        "contact_delete": "Eliminación cancelada",
        "task": "Creación cancelada",
        "task_update": "Modificación cancelada",
        "task_delete": "Eliminación cancelada",
        "file_delete": "Eliminación cancelada",
        "label_delete": "Eliminación cancelada",
        "email_filter_delete": "Eliminación cancelada",
        "reminder_delete": "Eliminación cancelada",
        "ticket_delete": "Eliminación cancelada",
        "sms": "SMS cancelado",
        "phone_call": "Llamada cancelada",
        "_default": "Acción cancelada",
    },
    "de": {
        "email": "Versand abgebrochen",
        "email_reply": "Antwort abgebrochen",
        "email_forward": "Weiterleitung abgebrochen",
        "mailbox_draft_send": "Senden des Entwurfs abgebrochen",
        "browser_commitment": "Senden des Formulars abgebrochen",
        "browser_takeover": "Übernahme abgelehnt",
        "browser_sign_in": "Anmeldung abgebrochen",
        "email_delete": "Löschung abgebrochen",
        "event": "Erstellung abgebrochen",
        "event_update": "Änderung abgebrochen",
        "event_delete": "Löschung abgebrochen",
        "event_answer": "Antwort abgebrochen",
        "file_share": "Freigabe abgebrochen",
        "contact": "Erstellung abgebrochen",
        "contact_update": "Änderung abgebrochen",
        "contact_delete": "Löschung abgebrochen",
        "task": "Erstellung abgebrochen",
        "task_update": "Änderung abgebrochen",
        "task_delete": "Löschung abgebrochen",
        "file_delete": "Löschung abgebrochen",
        "label_delete": "Löschung abgebrochen",
        "email_filter_delete": "Löschung abgebrochen",
        "reminder_delete": "Löschung abgebrochen",
        "ticket_delete": "Löschung abgebrochen",
        "sms": "SMS abgebrochen",
        "phone_call": "Anruf abgebrochen",
        "_default": "Aktion abgebrochen",
    },
    "it": {
        "email": "Invio annullato",
        "email_reply": "Risposta annullata",
        "email_forward": "Inoltro annullato",
        "mailbox_draft_send": "Invio della bozza annullato",
        "browser_commitment": "Invio del modulo annullato",
        "browser_takeover": "Presa di controllo rifiutata",
        "browser_sign_in": "Connessione annullata",
        "email_delete": "Eliminazione annullata",
        "event": "Creazione annullata",
        "event_update": "Modifica annullata",
        "event_delete": "Eliminazione annullata",
        "event_answer": "Risposta annullata",
        "file_share": "Condivisione annullata",
        "contact": "Creazione annullata",
        "contact_update": "Modifica annullata",
        "contact_delete": "Eliminazione annullata",
        "task": "Creazione annullata",
        "task_update": "Modifica annullata",
        "task_delete": "Eliminazione annullata",
        "file_delete": "Eliminazione annullata",
        "label_delete": "Eliminazione annullata",
        "email_filter_delete": "Eliminazione annullata",
        "reminder_delete": "Eliminazione annullata",
        "ticket_delete": "Eliminazione annullata",
        "sms": "SMS annullato",
        "phone_call": "Chiamata annullata",
        "_default": "Azione annullata",
    },
    "zh-CN": {
        "email": "发送已取消",
        "email_reply": "回复已取消",
        "email_forward": "转发已取消",
        "mailbox_draft_send": "草稿发送已取消",
        "browser_commitment": "表单提交已取消",
        "browser_takeover": "已放弃接手",
        "browser_sign_in": "已取消登录",
        "email_delete": "删除已取消",
        "event": "创建已取消",
        "event_update": "修改已取消",
        "event_delete": "删除已取消",
        "event_answer": "回复已取消",
        "file_share": "共享已取消",
        "contact": "创建已取消",
        "contact_update": "修改已取消",
        "contact_delete": "删除已取消",
        "task": "创建已取消",
        "task_update": "修改已取消",
        "task_delete": "删除已取消",
        "file_delete": "删除已取消",
        "label_delete": "删除已取消",
        "email_filter_delete": "删除已取消",
        "reminder_delete": "删除已取消",
        "ticket_delete": "删除已取消",
        "sms": "短信已取消",
        "phone_call": "通话已取消",
        "_default": "操作已取消",
    },
}

# ============================================================================
# ERROR MESSAGES
# ============================================================================
# Messages displayed when a draft execution fails.

DRAFT_ERROR_MESSAGES: dict[Language, str] = {
    "fr": "Erreur lors de l'exécution",
    "en": "Error during execution",
    "es": "Error durante la ejecución",
    "de": "Fehler bei der Ausführung",
    "it": "Errore durante l'esecuzione",
    "zh-CN": "执行时出错",
}


# Shown when a confirmed draft could NOT run because the same action is already
# on record without a result — a first attempt that failed, or one still in
# flight (ADR-263). Repeating it is the one thing the gate must not do, and
# reporting a success it knows nothing about is the one thing it must not say.
DRAFT_ALREADY_CLAIMED_MESSAGES: dict[Language, str] = {
    "fr": "Cette action est déjà enregistrée sans résultat connu : elle n'a pas "
    "été relancée. Vérifie avant de réessayer.",
    "en": "This action is already on record with no known result: it was not "
    "retried. Please check before trying again.",
    "es": "Esta acción ya está registrada sin resultado conocido: no se ha "
    "reintentado. Compruébalo antes de volver a intentarlo.",
    "de": "Diese Aktion ist bereits ohne bekanntes Ergebnis erfasst: Sie wurde "
    "nicht wiederholt. Bitte prüfe es, bevor du es erneut versuchst.",
    "it": "Questa azione è già registrata senza un risultato noto: non è stata "
    "ripetuta. Verifica prima di riprovare.",
    "zh-CN": "此操作已记录但结果未知：未重试。请先确认再重试。",
}


#: A sign-in with a kept login that did not happen (ADR-419): why, nothing typed said.
BROWSER_SIGN_IN_FAILED_MESSAGES: dict[Language, dict[str, str]] = {
    "fr": {
        "stale": "La page n'est plus sur ce site, ou l'accès gardé a été supprimé ou remplacé : rien n'a été tapé. Redemande-le pour reprendre.",
        "disabled": "Le coffre est désactivé sur cette instance : rien n'a été tapé.",
        "unreadable": "LIA ne peut plus ouvrir l'accès gardé pour ce site : rien n'a été tapé. Ressaisis-le dans Réglages › Coffre.",
        "no_form": "La page ne montre aucun formulaire de connexion de ce site : rien n'a été tapé.",
        "elsewhere": "Ce formulaire n'est pas celui du site, ou envoie ailleurs : rien n'a été tapé.",
        "no_password_step": "Après l'identifiant, le site n'a demandé aucun mot de passe : le mot de passe n'a pas été tapé.",
        "failed": "La connexion n'a pas pu se faire sur la page : le mot de passe n'a pas été envoyé.",
    },
    "en": {
        "stale": "The page is no longer on this site, or the kept login was deleted or replaced: nothing was typed. Ask again to start over.",
        "disabled": "The vault is switched off on this instance: nothing was typed.",
        "unreadable": "LIA can no longer open the login kept for this site: nothing was typed. Type it again in Settings › Vault.",
        "no_form": "The page shows no sign-in form of this site: nothing was typed.",
        "elsewhere": "This form is not the site's own, or sends elsewhere: nothing was typed.",
        "no_password_step": "After the identifier, the site asked for no password: the password was not typed.",
        "failed": "The sign-in could not be made on the page: the password was not sent.",
    },
    "es": {
        "stale": "La página ya no está en este sitio, o el acceso guardado se eliminó o se reemplazó: no se escribió nada. Pídelo de nuevo para volver a empezar.",
        "disabled": "La caja fuerte está desactivada en esta instancia: no se escribió nada.",
        "unreadable": "LIA ya no puede abrir el acceso guardado para este sitio: no se escribió nada. Vuelve a escribirlo en Ajustes › Caja fuerte.",
        "no_form": "La página no muestra ningún formulario de inicio de sesión de este sitio: no se escribió nada.",
        "elsewhere": "Este formulario no es el del sitio, o envía a otra parte: no se escribió nada.",
        "no_password_step": "Tras el identificador, el sitio no pidió ninguna contraseña: la contraseña no se escribió.",
        "failed": "No se pudo iniciar sesión en la página: la contraseña no se envió.",
    },
    "de": {
        "stale": "Die Seite ist nicht mehr auf dieser Website, oder der aufbewahrte Zugang wurde gelöscht oder ersetzt: Es wurde nichts eingetippt. Frag erneut, um neu zu beginnen.",
        "disabled": "Der Tresor ist auf dieser Instanz ausgeschaltet: Es wurde nichts eingegeben.",
        "unreadable": "LIA kann den für diese Website aufbewahrten Zugang nicht mehr öffnen: Es wurde nichts eingetippt. Gib ihn unter Einstellungen › Tresor erneut ein.",
        "no_form": "Die Seite zeigt kein Anmeldeformular dieser Website: Es wurde nichts eingetippt.",
        "elsewhere": "Dieses Formular gehört nicht zur Website oder sendet anderswohin: Es wurde nichts eingetippt.",
        "no_password_step": "Nach der Kennung hat die Website kein Passwort verlangt: Das Passwort wurde nicht eingetippt.",
        "failed": "Die Anmeldung konnte auf der Seite nicht erfolgen: Das Passwort wurde nicht gesendet.",
    },
    "it": {
        "stale": "La pagina non è più su questo sito, oppure l'accesso conservato è stato eliminato o sostituito: non è stato digitato nulla. Chiedilo di nuovo per ricominciare.",
        "disabled": "La cassaforte è disattivata su questa istanza: non è stato digitato nulla.",
        "unreadable": "LIA non riesce più ad aprire l'accesso conservato per questo sito: non è stato digitato nulla. Riscrivilo in Impostazioni › Cassaforte.",
        "no_form": "La pagina non mostra alcun modulo di accesso di questo sito: non è stato digitato nulla.",
        "elsewhere": "Questo modulo non è quello del sito, o invia altrove: non è stato digitato nulla.",
        "no_password_step": "Dopo l'identificativo, il sito non ha chiesto alcuna password: la password non è stata digitata.",
        "failed": "Non è stato possibile accedere sulla pagina: la password non è stata inviata.",
    },
    "zh-CN": {
        "stale": "页面已不在该网站上，或已保存的登录信息已被删除或替换：未输入任何内容。请重新提出请求。",
        "disabled": "此实例已关闭保险箱：没有输入任何内容。",
        "unreadable": "LIA 已无法打开为该网站保存的登录信息：未输入任何内容。请在 设置 › 保险箱 中重新输入。",
        "no_form": "页面上没有该网站的登录表单：未输入任何内容。",
        "elsewhere": "该表单不属于此网站，或会发送到别处：未输入任何内容。",
        "no_password_step": "输入账号后，网站没有要求输入密码：未输入密码。",
        "failed": "无法在页面上完成登录：密码未发送。",
    },
}


#: A confirmed browser commitment whose page changed since its card (ADR-059): not sent.
BROWSER_COMMITMENT_STALE_MESSAGES: dict[Language, str] = {
    "fr": "La page a changé depuis la confirmation demandée, ou n'est plus ouverte : rien n'a "
    "été envoyé. Redemande-le pour reprendre.",
    "en": "The page changed since the confirmation was asked, or is no longer open: nothing "
    "was sent. Ask again to start over.",
    "es": "La página ha cambiado desde que se pidió la confirmación, o ya no está abierta: no "
    "se ha enviado nada. Pídelo de nuevo para volver a empezar.",
    "de": "Die Seite hat sich seit der Bestätigungsfrage geändert oder ist nicht mehr "
    "geöffnet: Es wurde nichts gesendet. Frag erneut, um neu zu beginnen.",
    "it": "La pagina è cambiata da quando è stata chiesta la conferma, o non è più aperta: "
    "non è stato inviato nulla. Chiedilo di nuovo per ricominciare.",
    "zh-CN": "自请求确认以来页面已更改或已关闭：未提交任何内容。请重新提出请求。",
}


# ============================================================================
# DRAFT SUMMARY LABELS
# ============================================================================
# Labels for get_summary() method - brief one-line draft descriptions.
# Used in LLM summaries and HITL question headers.
# Format: {type}_{action} where action is: to, at, on, delete, update, create

DRAFT_SUMMARY_LABELS: dict[Language, dict[str, str]] = {
    "fr": {
        # Email actions
        "email_to": "Email à {to}",
        "email_reply_to": "Réponse à {to}",
        "email_forward_to": "Transfert à {to}",
        "email_delete": "Suppression email : {subject}",
        # Event actions
        "event_create": "Événement : {summary} le {start}",
        "event_update": "Modification événement : {summary}",
        "event_delete": "Suppression événement : {summary}",
        "event_answer": "Réponse à l'invitation : {summary}",
        "file_share": "Partage de {name} avec {email}",
        # Contact actions
        "contact_create": "Contact : {name}",
        "contact_update": "Modification contact : {name}",
        "contact_delete": "Suppression contact : {name}",
        # Task actions
        "task_create": "Tâche : {title}",
        "task_update": "Modification tâche : {title}",
        "task_delete": "Suppression tâche : {title}",
        # File actions
        "file_delete": "Suppression fichier : {name}",
        # Label actions
        "label_delete": "Suppression label : {name}",
        # Phone call action
        "sms": "SMS à {name} : {excerpt}",
        "phone_call": "Appel à {name} : {objective}",
        # Draft header
        "draft_created": "📄 **Brouillon créé** : {title}",
        "action_required": "**Action requise** : confirme, modifie ou annule.",
        "devops_task": "Tâche serveur {server} : {task}",
        # Nine draft types reached no branch at all before lot 13 and were
        # titled « Draft (tool_call) » — the enum value, in English, in every
        # language. See drafts/summary_renderer.py, whose boot assert is what
        # keeps this list complete.
        "reminder_delete": "Suppression rappel : {content}",
        "ticket_delete": "Suppression ticket : {title}",
        "scheduled_action": "Automatisation : {title}",
        "peer_message": "Message à {name}",
        "vacation_responder_on": "Réponse automatique : {subject}",
        "vacation_responder_off": "Désactivation de la réponse automatique",
        "email_filter": "Filtre email : {criteria}",
        "email_filter_delete": "Suppression du filtre : {criteria}",
        "tool_call": "Action : {tool}",
        "browser_commitment": "Envoi de « {label} » sur {site}",
        "browser_takeover": "Prise en main de {site}",
        "browser_sign_in": "Se connecter à {site} en tant que {identifier}",
        "sandbox_egress": "Accès internet : {hosts}",
        "spreadsheet_write": "Écriture dans {file} ({sheet})",
        "document_append": "Ajout dans {file}",
        "document_replace": "Réécriture de {file}",
    },
    "en": {
        "email_to": "Email to {to}",
        "email_reply_to": "Reply to {to}",
        "email_forward_to": "Forward to {to}",
        "email_delete": "Delete email: {subject}",
        "event_create": "Event: {summary} on {start}",
        "event_update": "Update event: {summary}",
        "event_delete": "Delete event: {summary}",
        "event_answer": "Answer the invitation: {summary}",
        "file_share": "Share {name} with {email}",
        "contact_create": "Contact: {name}",
        "contact_update": "Update contact: {name}",
        "contact_delete": "Delete contact: {name}",
        "task_create": "Task: {title}",
        "task_update": "Update task: {title}",
        "task_delete": "Delete task: {title}",
        "file_delete": "Delete file: {name}",
        "label_delete": "Delete label: {name}",
        "sms": "SMS to {name}: {excerpt}",
        "phone_call": "Call to {name}: {objective}",
        "draft_created": "📄 **Draft created**: {title}",
        "action_required": "**Action required**: confirm, edit, or cancel.",
        "devops_task": "Server task on {server}: {task}",
        # Nine draft types reached no branch at all before lot 13 and were
        # titled « Draft (tool_call) » — the enum value, in English, in every
        # language. See drafts/summary_renderer.py, whose boot assert is what
        # keeps this list complete.
        "reminder_delete": "Delete reminder: {content}",
        "ticket_delete": "Delete ticket: {title}",
        "scheduled_action": "Automation: {title}",
        "peer_message": "Message to {name}",
        "vacation_responder_on": "Auto-reply: {subject}",
        "vacation_responder_off": "Turn off the auto-reply",
        "email_filter": "Email filter: {criteria}",
        "email_filter_delete": "Delete filter: {criteria}",
        "tool_call": "Action: {tool}",
        "browser_commitment": "Send “{label}” on {site}",
        "browser_takeover": "Take the wheel on {site}",
        "browser_sign_in": "Sign in to {site} as {identifier}",
        "sandbox_egress": "Internet access: {hosts}",
        "spreadsheet_write": "Write to {file} ({sheet})",
        "document_append": "Append to {file}",
        "document_replace": "Rewrite {file}",
    },
    "es": {
        "email_to": "Email a {to}",
        "email_reply_to": "Respuesta a {to}",
        "email_forward_to": "Reenvío a {to}",
        "email_delete": "Eliminación email: {subject}",
        "event_create": "Evento: {summary} el {start}",
        "event_update": "Modificación evento: {summary}",
        "event_delete": "Eliminación evento: {summary}",
        "event_answer": "Responder a la invitación: {summary}",
        "file_share": "Compartir {name} con {email}",
        "contact_create": "Contacto: {name}",
        "contact_update": "Modificación contacto: {name}",
        "contact_delete": "Eliminación contacto: {name}",
        "task_create": "Tarea: {title}",
        "task_update": "Modificación tarea: {title}",
        "task_delete": "Eliminación tarea: {title}",
        "file_delete": "Eliminación archivo: {name}",
        "label_delete": "Eliminar etiqueta: {name}",
        "sms": "SMS a {name}: {excerpt}",
        "phone_call": "Llamada a {name}: {objective}",
        "draft_created": "📄 **Borrador creado**: {title}",
        "action_required": "**Acción requerida**: confirma, modifica o cancela.",
        "devops_task": "Tarea de servidor en {server}: {task}",
        # Nine draft types reached no branch at all before lot 13 and were
        # titled « Draft (tool_call) » — the enum value, in English, in every
        # language. See drafts/summary_renderer.py, whose boot assert is what
        # keeps this list complete.
        "reminder_delete": "Eliminar recordatorio: {content}",
        "ticket_delete": "Eliminar ticket: {title}",
        "scheduled_action": "Automatización: {title}",
        "peer_message": "Mensaje a {name}",
        "vacation_responder_on": "Respuesta automática: {subject}",
        "vacation_responder_off": "Desactivar la respuesta automática",
        "email_filter": "Filtro de correo: {criteria}",
        "email_filter_delete": "Eliminar filtro: {criteria}",
        "tool_call": "Acción: {tool}",
        "browser_commitment": "Enviar «{label}» en {site}",
        "browser_takeover": "Tomar el control en {site}",
        "browser_sign_in": "Iniciar sesión en {site} como {identifier}",
        "sandbox_egress": "Acceso a internet: {hosts}",
        "spreadsheet_write": "Escritura en {file} ({sheet})",
        "document_append": "Añadir en {file}",
        "document_replace": "Reescribir {file}",
    },
    "de": {
        "email_to": "E-Mail an {to}",
        "email_reply_to": "Antwort an {to}",
        "email_forward_to": "Weiterleitung an {to}",
        "email_delete": "E-Mail löschen: {subject}",
        "event_create": "Termin: {summary} am {start}",
        "event_update": "Termin ändern: {summary}",
        "event_delete": "Termin löschen: {summary}",
        "event_answer": "Einladung beantworten: {summary}",
        "file_share": "{name} mit {email} teilen",
        "contact_create": "Kontakt: {name}",
        "contact_update": "Kontakt ändern: {name}",
        "contact_delete": "Kontakt löschen: {name}",
        "task_create": "Aufgabe: {title}",
        "task_update": "Aufgabe ändern: {title}",
        "task_delete": "Aufgabe löschen: {title}",
        "file_delete": "Datei löschen: {name}",
        "label_delete": "Label löschen: {name}",
        "sms": "SMS an {name}: {excerpt}",
        "phone_call": "Anruf an {name}: {objective}",
        "draft_created": "📄 **Entwurf erstellt**: {title}",
        "action_required": "**Aktion erforderlich**: bestätigen, bearbeiten oder abbrechen.",
        "devops_task": "Serveraufgabe auf {server}: {task}",
        # Nine draft types reached no branch at all before lot 13 and were
        # titled « Draft (tool_call) » — the enum value, in English, in every
        # language. See drafts/summary_renderer.py, whose boot assert is what
        # keeps this list complete.
        "reminder_delete": "Erinnerung löschen: {content}",
        "ticket_delete": "Ticket löschen: {title}",
        "scheduled_action": "Automatisierung: {title}",
        "peer_message": "Nachricht an {name}",
        "vacation_responder_on": "Abwesenheitsnotiz: {subject}",
        "vacation_responder_off": "Abwesenheitsnotiz deaktivieren",
        "email_filter": "E-Mail-Filter: {criteria}",
        "email_filter_delete": "Filter löschen: {criteria}",
        "tool_call": "Aktion: {tool}",
        "browser_commitment": "„{label}“ auf {site} senden",
        "browser_takeover": "Steuer auf {site} übernehmen",
        "browser_sign_in": "Bei {site} als {identifier} anmelden",
        "sandbox_egress": "Internetzugriff: {hosts}",
        "spreadsheet_write": "Schreiben in {file} ({sheet})",
        "document_append": "Hinzufügen in {file}",
        "document_replace": "Neufassung von {file}",
    },
    "it": {
        "email_to": "Email a {to}",
        "email_reply_to": "Risposta a {to}",
        "email_forward_to": "Inoltro a {to}",
        "email_delete": "Eliminazione email: {subject}",
        "event_create": "Evento: {summary} il {start}",
        "event_update": "Modifica evento: {summary}",
        "event_delete": "Elimina evento: {summary}",
        "event_answer": "Rispondi all'invito: {summary}",
        "file_share": "Condividi {name} con {email}",
        "contact_create": "Contatto: {name}",
        "contact_update": "Modifica contatto: {name}",
        "contact_delete": "Elimina contatto: {name}",
        "task_create": "Attività: {title}",
        "task_update": "Modifica attività: {title}",
        "task_delete": "Elimina attività: {title}",
        "file_delete": "Elimina file: {name}",
        "label_delete": "Elimina etichetta: {name}",
        "sms": "SMS a {name}: {excerpt}",
        "phone_call": "Chiamata a {name}: {objective}",
        "draft_created": "📄 **Bozza creata**: {title}",
        "action_required": "**Azione richiesta**: conferma, modifica o annulla.",
        "devops_task": "Attività server su {server}: {task}",
        # Nine draft types reached no branch at all before lot 13 and were
        # titled « Draft (tool_call) » — the enum value, in English, in every
        # language. See drafts/summary_renderer.py, whose boot assert is what
        # keeps this list complete.
        "reminder_delete": "Eliminazione promemoria: {content}",
        "ticket_delete": "Eliminazione ticket: {title}",
        "scheduled_action": "Automazione: {title}",
        "peer_message": "Messaggio a {name}",
        "vacation_responder_on": "Risposta automatica: {subject}",
        "vacation_responder_off": "Disattivazione della risposta automatica",
        "email_filter": "Filtro email: {criteria}",
        "email_filter_delete": "Eliminazione filtro: {criteria}",
        "tool_call": "Azione: {tool}",
        "browser_commitment": "Inviare «{label}» su {site}",
        "browser_takeover": "Prendere il controllo su {site}",
        "browser_sign_in": "Accedere a {site} come {identifier}",
        "sandbox_egress": "Accesso a internet: {hosts}",
        "spreadsheet_write": "Scrittura in {file} ({sheet})",
        "document_append": "Aggiunta in {file}",
        "document_replace": "Riscrittura di {file}",
    },
    "zh-CN": {
        "email_to": "发送邮件给 {to}",
        "email_reply_to": "回复 {to}",
        "email_forward_to": "转发给 {to}",
        "email_delete": "删除邮件：{subject}",
        "event_create": "事件：{summary} 于 {start}",
        "event_update": "修改事件：{summary}",
        "event_delete": "删除事件：{summary}",
        "event_answer": "回复邀请：{summary}",
        "file_share": "与 {email} 共享 {name}",
        "contact_create": "联系人：{name}",
        "contact_update": "修改联系人：{name}",
        "contact_delete": "删除联系人：{name}",
        "task_create": "任务：{title}",
        "task_update": "修改任务：{title}",
        "task_delete": "删除任务：{title}",
        "file_delete": "删除文件：{name}",
        "label_delete": "删除标签：{name}",
        "sms": "发给 {name} 的短信：{excerpt}",
        "phone_call": "致电 {name}：{objective}",
        "draft_created": "📄 **草稿已创建**：{title}",
        "action_required": "**需要操作**：确认、修改或取消。",
        "devops_task": "服务器任务 {server}：{task}",
        # Nine draft types reached no branch at all before lot 13 and were
        # titled « Draft (tool_call) » — the enum value, in English, in every
        # language. See drafts/summary_renderer.py, whose boot assert is what
        # keeps this list complete.
        "reminder_delete": "删除提醒：{content}",
        "ticket_delete": "删除工单：{title}",
        "scheduled_action": "自动化：{title}",
        "peer_message": "发送给 {name} 的消息",
        "vacation_responder_on": "自动回复：{subject}",
        "vacation_responder_off": "关闭自动回复",
        "email_filter": "邮件过滤器：{criteria}",
        "email_filter_delete": "删除过滤器：{criteria}",
        "tool_call": "操作：{tool}",
        "browser_commitment": "在 {site} 上提交「{label}」",
        "browser_takeover": "接手 {site} 的页面",
        "browser_sign_in": "以 {identifier} 登录 {site}",
        "sandbox_egress": "互联网访问：{hosts}",
        "spreadsheet_write": "写入 {file}（{sheet}）",
        "document_append": "追加到 {file}",
        "document_replace": "重写 {file}",
    },
}

# ============================================================================
# DRAFT PREVIEW LABELS
# ============================================================================
# Field labels for get_detailed_preview() method - detailed draft content display.
# Used in HITL confirmation flow to show full draft details before execution.

DRAFT_PREVIEW_LABELS: dict[Language, dict[str, str]] = {
    "fr": {
        "to": "Destinataire",
        "cc": "Cc",
        "bcc": "Cci",
        "subject": "Objet",
        "no_subject": "(sans objet)",
        "steps": "Étapes",
        "body": "Message",
        "from": "De",
        "date": "Date",
        "attachments": "Pièces jointes",
        "already_answered": "Déjà répondu",
        "event": "Événement",
        "start": "Début",
        "end": "Fin",
        "location": "Lieu",
        "attendees": "Participants",
        "answer": "Ta réponse",
        "answer_accepted": "Accepter",
        "answer_tentative": "Peut-être",
        "answer_declined": "Refuser",
        "organizer": "Organisation",
        "shared_with": "Partagé avec",
        "access": "Accès",
        "access_reader": "Peut lire",
        "access_writer": "Peut modifier",
        "reminder": "Rappel",
        "reminder_none": "Aucun",
        "reminder_at_start": "Au début",
        "reminder_before": "{minutes} min avant",
        "availability": "Disponibilité",
        "shows_free": "Libre",
        "shows_busy": "Occupé",
        "visibility": "Visibilité",
        "is_private": "Privé",
        "is_default": "Par défaut",
        "contact": "Contact",
        "email": "Email",
        "phone": "Téléphone",
        "organization": "Organisation",
        "address": "Adresse",
        "task": "Tâche",
        "due": "Échéance",
        "due_removed": "retirée",
        "file": "Fichier",
        "changes": "Modifications",
        "type": "Type",
        "label": "Label",
        "label_parent": "Label parent",
        "sublabels_to_delete": "Sous-labels à supprimer",
        "sublabels_included": "Sous-labels inclus",
        "recipient": "Destinataire",
        "message": "Message",
        "callee": "Correspondant",
        "sms_hand_off": "Remis à ton iPhone par un e-mail de ta boîte ; ton iPhone l’envoie depuis ton numéro.",
        "objective": "Objectif",
        "title": "Titre",
        "schedule": "Planification",
        "instruction": "Instruction",
        "server": "Serveur",
        "tool": "Outil",
        "hosts_unknown": "Hôtes à autoriser",
        "hosts_known": "Déjà permis",
        "purpose": "Motif",
        "turn_data": "Données du tour",
        "turn_data_none": "aucune",
        "turn_data_too_large": "trop volumineuses pour suivre",
        "third_party_skill_note": "Cette skill a été écrite ailleurs. N'envoie les données du tour que si tu lui fais confiance.",
        "stdout": "Résultat",
        "traceback": "Erreur",
        "details": "Détails",
        "site": "Site",
        "control": "Bouton",
        "commits_contact": "Cet envoi transmet un moyen de te joindre ou ton nom.",
        "commits_account": "Cet envoi agit sous ton compte sur ce site.",
        "takeover_reason": "Raison",
        "takeover_sign_in": "Une connexion à faire toi-même",
        "takeover_human_check": "Une vérification humaine (CAPTCHA) à passer toi-même",
        "identifier": "Identifiant",
        "sign_in_note": "Le mot de passe que tu as gardé dans ton coffre est tapé par LIA, sur ce site seulement : aucun modèle ne le voit.",
        "sign_in_note_with_code": "Le mot de passe que tu as gardé dans ton coffre, et le code tiré de ta clé d'authentificateur, sont tapés par LIA, sur ce site seulement : aucun modèle ne les voit.",
        "takeover_note": "Tu agis toi-même sur la page : rien de ce que tu tapes n'est montré à LIA, qui reprend quand tu as fini.",
        "browser_takeover_question": "Cette étape t'appartient : veux-tu prendre la main depuis la carte ?",
        "browser_takeover_still_waits": "La page t'attend toujours : c'est depuis la carte que tu prends la main, et je reprends dès que tu as fini. Veux-tu la prendre, ou annuler ?",
        "commands": "Commandes",
        "video_conference": "Visioconférence",
        "video_conference_included": "Incluse",
        "all_day": "journée entière",
        "vacation_disabled": "La réponse automatique sera désactivée",
        "sheet": "Feuille",
        "range": "Plage",
        "text": "Texte",
        "query": "Requête",
        "filter_archive": "Les messages seront archivés",
        "filter_mark_read": "Les messages seront marqués comme lus",
        "filter_with_attachment": "Uniquement avec une pièce jointe",
        "filter_forward": "Transfère à",
        "filter_does_archive": "Il archive ces messages",
        "filter_does_mark_read": "Il les marque comme lus",
        "filter_delete_effect": "Les messages déjà triés restent où ils sont. Les prochains ne seront plus triés",
        # Not a label: what a preview row puts between one and its value.
        # A literal ": " in the renderer would publish English punctuation
        # in six languages.
        "separator": " : ",
    },
    "en": {
        "to": "To",
        "cc": "Cc",
        "bcc": "Bcc",
        "subject": "Subject",
        "no_subject": "(no subject)",
        "steps": "Steps",
        "body": "Message",
        "from": "From",
        "date": "Date",
        "attachments": "Attachments",
        "already_answered": "Already answered",
        "event": "Event",
        "start": "Start",
        "end": "End",
        "location": "Location",
        "attendees": "Attendees",
        "answer": "Your answer",
        "answer_accepted": "Accept",
        "answer_tentative": "Maybe",
        "answer_declined": "Decline",
        "organizer": "Organiser",
        "shared_with": "Shared with",
        "access": "Access",
        "access_reader": "Can read",
        "access_writer": "Can edit",
        "reminder": "Reminder",
        "reminder_none": "None",
        "reminder_at_start": "When it starts",
        "reminder_before": "{minutes} min before",
        "availability": "Availability",
        "shows_free": "Free",
        "shows_busy": "Busy",
        "visibility": "Visibility",
        "is_private": "Private",
        "is_default": "Default",
        "contact": "Contact",
        "email": "Email",
        "phone": "Phone",
        "organization": "Organization",
        "address": "Address",
        "task": "Task",
        "due": "Due",
        "due_removed": "removed",
        "file": "File",
        "changes": "Changes",
        "type": "Type",
        "label": "Label",
        "label_parent": "Parent label",
        "sublabels_to_delete": "Sub-labels to delete",
        "sublabels_included": "Sub-labels included",
        "recipient": "Recipient",
        "message": "Message",
        "callee": "Callee",
        "sms_hand_off": "Handed to your iPhone by an e-mail from your mailbox; your iPhone sends it from your number.",
        "objective": "Objective",
        "title": "Title",
        "schedule": "Schedule",
        "instruction": "Instruction",
        "server": "Server",
        "tool": "Tool",
        "hosts_unknown": "Hosts to allow",
        "hosts_known": "Already permitted",
        "purpose": "Purpose",
        "turn_data": "Turn data",
        "turn_data_none": "none",
        "turn_data_too_large": "too large to travel",
        "third_party_skill_note": "This skill was written elsewhere. Send the turn's data only if you trust it.",
        "stdout": "Output",
        "traceback": "Error",
        "details": "Details",
        "site": "Site",
        "control": "Button",
        "commits_contact": "This sends a way to reach you or your name.",
        "commits_account": "This acts under your account on this site.",
        "takeover_reason": "Why",
        "takeover_sign_in": "A sign-in only you can do",
        "takeover_human_check": "A human check (CAPTCHA) only you can pass",
        "identifier": "Identifier",
        "sign_in_note": "The password you kept in your vault is typed by LIA, on this site only: no model sees it.",
        "sign_in_note_with_code": "The password you kept in your vault, and the code drawn from your authenticator key, are typed by LIA, on this site only: no model sees them.",
        "takeover_note": "You act on the page yourself: nothing you type is shown to LIA, which goes on when you are done.",
        "browser_takeover_question": "This step is yours: will you take the wheel from the card?",
        "browser_takeover_still_waits": "The page is still waiting for you: the wheel is taken from the card, and I go on as soon as you are done. Will you take it, or cancel?",
        "commands": "Commands",
        "video_conference": "Video call",
        "video_conference_included": "Included",
        "all_day": "all day",
        "vacation_disabled": "The auto-reply will be turned off",
        "sheet": "Sheet",
        "range": "Range",
        "text": "Text",
        "query": "Query",
        "filter_archive": "Matching messages will be archived",
        "filter_mark_read": "Matching messages will be marked as read",
        "filter_with_attachment": "Only with an attachment",
        "filter_forward": "Forwards to",
        "filter_does_archive": "It archives these messages",
        "filter_does_mark_read": "It marks them as read",
        "filter_delete_effect": "Mail already sorted stays where it is. The next messages will no longer be sorted",
        # Not a label: what a preview row puts between one and its value.
        # A literal ": " in the renderer would publish English punctuation
        # in six languages.
        "separator": ": ",
    },
    "es": {
        "to": "Destinatario",
        "cc": "Cc",
        "bcc": "Cco",
        "subject": "Asunto",
        "no_subject": "(sin asunto)",
        "steps": "Pasos",
        "body": "Mensaje",
        "from": "De",
        "date": "Fecha",
        "attachments": "Adjuntos",
        "already_answered": "Ya respondido",
        "event": "Evento",
        "start": "Inicio",
        "end": "Fin",
        "location": "Ubicación",
        "attendees": "Asistentes",
        "answer": "Tu respuesta",
        "answer_accepted": "Aceptar",
        "answer_tentative": "Quizás",
        "answer_declined": "Rechazar",
        "organizer": "Organización",
        "shared_with": "Compartido con",
        "access": "Acceso",
        "access_reader": "Puede leer",
        "access_writer": "Puede editar",
        "reminder": "Recordatorio",
        "reminder_none": "Ninguno",
        "reminder_at_start": "Al empezar",
        "reminder_before": "{minutes} min antes",
        "availability": "Disponibilidad",
        "shows_free": "Libre",
        "shows_busy": "Ocupado",
        "visibility": "Visibilidad",
        "is_private": "Privado",
        "is_default": "Predeterminada",
        "contact": "Contacto",
        "email": "Email",
        "phone": "Teléfono",
        "organization": "Organización",
        "address": "Dirección",
        "task": "Tarea",
        "due": "Vencimiento",
        "due_removed": "eliminado",
        "file": "Archivo",
        "changes": "Cambios",
        "type": "Tipo",
        "label": "Etiqueta",
        "label_parent": "Etiqueta padre",
        "sublabels_to_delete": "Subetiquetas a eliminar",
        "sublabels_included": "Subetiquetas incluidas",
        "recipient": "Destinatario",
        "message": "Mensaje",
        "callee": "Interlocutor",
        "sms_hand_off": "Se entrega a tu iPhone mediante un correo de tu buzón; tu iPhone lo envía desde tu número.",
        "objective": "Objetivo",
        "title": "Título",
        "schedule": "Programación",
        "instruction": "Instrucción",
        "server": "Servidor",
        "tool": "Herramienta",
        "hosts_unknown": "Hosts a autorizar",
        "hosts_known": "Ya permitidos",
        "purpose": "Motivo",
        "turn_data": "Datos del turno",
        "turn_data_none": "ninguno",
        "turn_data_too_large": "demasiado voluminosos para viajar",
        "third_party_skill_note": "Esta skill fue escrita en otro lugar. Envía los datos del turno solo si confías en ella.",
        "stdout": "Resultado",
        "traceback": "Error",
        "details": "Detalles",
        "site": "Sitio",
        "control": "Botón",
        "commits_contact": "Este envío transmite una forma de contactarte o tu nombre.",
        "commits_account": "Este envío actúa con tu cuenta en este sitio.",
        "takeover_reason": "Motivo",
        "takeover_sign_in": "Un inicio de sesión que solo tú puedes hacer",
        "takeover_human_check": "Una verificación humana (CAPTCHA) que solo tú puedes superar",
        "identifier": "Identificador",
        "sign_in_note": "LIA escribe la contraseña que guardaste en tu caja fuerte, solo en este sitio: ningún modelo la ve.",
        "sign_in_note_with_code": "La contraseña que guardaste en tu caja fuerte, y el código sacado de tu clave del autenticador, los escribe LIA, solo en este sitio: ningún modelo los ve.",
        "takeover_note": "Actúas tú mismo en la página: nada de lo que escribes se muestra a LIA, que continúa cuando terminas.",
        "browser_takeover_question": "Este paso te corresponde: ¿quieres tomar el control desde la tarjeta?",
        "browser_takeover_still_waits": "La página te sigue esperando: el control se toma desde la tarjeta, y continúo en cuanto termines. ¿Quieres tomarlo o cancelar?",
        "commands": "Comandos",
        "video_conference": "Videollamada",
        "video_conference_included": "Incluida",
        "all_day": "todo el día",
        "vacation_disabled": "La respuesta automática se desactivará",
        "sheet": "Hoja",
        "range": "Rango",
        "text": "Texto",
        "query": "Consulta",
        "filter_archive": "Los mensajes coincidentes se archivarán",
        "filter_mark_read": "Los mensajes coincidentes se marcarán como leídos",
        "filter_with_attachment": "Solo con un archivo adjunto",
        "filter_forward": "Reenvía a",
        "filter_does_archive": "Archiva estos mensajes",
        "filter_does_mark_read": "Los marca como leídos",
        "filter_delete_effect": "Los mensajes ya clasificados se quedan donde están. Los siguientes ya no se clasificarán",
        # Not a label: what a preview row puts between one and its value.
        # A literal ": " in the renderer would publish English punctuation
        # in six languages.
        "separator": ": ",
    },
    "de": {
        "to": "An",
        "cc": "Cc",
        "bcc": "Bcc",
        "subject": "Betreff",
        "no_subject": "(kein Betreff)",
        "steps": "Schritte",
        "body": "Nachricht",
        "from": "Von",
        "date": "Datum",
        "attachments": "Anhänge",
        "already_answered": "Bereits beantwortet",
        "event": "Termin",
        "start": "Beginn",
        "end": "Ende",
        "location": "Ort",
        "attendees": "Teilnehmer",
        "answer": "Deine Antwort",
        "answer_accepted": "Zusagen",
        "answer_tentative": "Vielleicht",
        "answer_declined": "Absagen",
        "organizer": "Organisation",
        "shared_with": "Geteilt mit",
        "access": "Zugriff",
        "access_reader": "Kann lesen",
        "access_writer": "Kann bearbeiten",
        "reminder": "Erinnerung",
        "reminder_none": "Keine",
        "reminder_at_start": "Zu Beginn",
        "reminder_before": "{minutes} Min. vorher",
        "availability": "Verfügbarkeit",
        "shows_free": "Frei",
        "shows_busy": "Beschäftigt",
        "visibility": "Sichtbarkeit",
        "is_private": "Privat",
        "is_default": "Standard",
        "contact": "Kontakt",
        "email": "E-Mail",
        "phone": "Telefon",
        "organization": "Organisation",
        "address": "Adresse",
        "task": "Aufgabe",
        "due": "Fällig",
        "due_removed": "entfernt",
        "file": "Datei",
        "changes": "Änderungen",
        "type": "Typ",
        "label": "Label",
        "label_parent": "Übergeordnetes Label",
        "sublabels_to_delete": "Zu löschende Unterlabels",
        "sublabels_included": "Enthaltene Unterlabels",
        "recipient": "Empfänger",
        "message": "Nachricht",
        "callee": "Angerufener",
        "sms_hand_off": "Per E-Mail aus deinem Postfach an dein iPhone übergeben; dein iPhone sendet sie von deiner Nummer.",
        "objective": "Ziel",
        "title": "Titel",
        "schedule": "Zeitplan",
        "instruction": "Anweisung",
        "server": "Server",
        "tool": "Werkzeug",
        "hosts_unknown": "Freizugebende Hosts",
        "hosts_known": "Bereits erlaubt",
        "purpose": "Zweck",
        "turn_data": "Daten des Durchgangs",
        "turn_data_none": "keine",
        "turn_data_too_large": "zu umfangreich zum Mitgeben",
        "third_party_skill_note": "Dieser Skill wurde anderswo geschrieben. Sende die Daten des Durchgangs nur mit, wenn du ihm vertraust.",
        "stdout": "Ergebnis",
        "traceback": "Fehler",
        "details": "Details",
        "site": "Website",
        "control": "Schaltfläche",
        "commits_contact": "Damit wird eine Kontaktmöglichkeit oder dein Name übermittelt.",
        "commits_account": "Das geschieht mit deinem Konto auf dieser Website.",
        "takeover_reason": "Grund",
        "takeover_sign_in": "Eine Anmeldung, die nur du vornehmen kannst",
        "takeover_human_check": "Eine Menschenprüfung (CAPTCHA), die nur du bestehen kannst",
        "identifier": "Kennung",
        "sign_in_note": "LIA tippt das Passwort aus deinem Tresor ein, nur auf dieser Website: Kein Modell sieht es.",
        "sign_in_note_with_code": "Das Passwort aus deinem Tresor und den Code aus deinem Authenticator-Schlüssel gibt LIA nur auf dieser Website ein: Kein Modell sieht sie.",
        "takeover_note": "Du handelst selbst auf der Seite: Nichts, was du tippst, wird LIA gezeigt; LIA macht weiter, wenn du fertig bist.",
        "browser_takeover_question": "Dieser Schritt gehört dir: Möchtest du das Steuer über die Karte übernehmen?",
        "browser_takeover_still_waits": "Die Seite wartet noch auf dich: Das Steuer übernimmst du über die Karte, und ich mache weiter, sobald du fertig bist. Möchtest du es übernehmen oder abbrechen?",
        "commands": "Befehle",
        "video_conference": "Videokonferenz",
        "video_conference_included": "Inbegriffen",
        "all_day": "ganztägig",
        "vacation_disabled": "Die Abwesenheitsnotiz wird deaktiviert",
        "sheet": "Tabellenblatt",
        "range": "Bereich",
        "text": "Text",
        "query": "Abfrage",
        "filter_archive": "Passende Nachrichten werden archiviert",
        "filter_mark_read": "Passende Nachrichten werden als gelesen markiert",
        "filter_with_attachment": "Nur mit Anhang",
        "filter_forward": "Leitet weiter an",
        "filter_does_archive": "Er archiviert diese Nachrichten",
        "filter_does_mark_read": "Er markiert sie als gelesen",
        "filter_delete_effect": "Bereits sortierte Nachrichten bleiben, wo sie sind. Die nächsten werden nicht mehr sortiert",
        # Not a label: what a preview row puts between one and its value.
        # A literal ": " in the renderer would publish English punctuation
        # in six languages.
        "separator": ": ",
    },
    "it": {
        "to": "Destinatario",
        "cc": "Cc",
        "bcc": "Ccn",
        "subject": "Oggetto",
        "no_subject": "(senza oggetto)",
        "steps": "Passaggi",
        "body": "Messaggio",
        "from": "Da",
        "date": "Data",
        "attachments": "Allegati",
        "already_answered": "Già risposto",
        "event": "Evento",
        "start": "Inizio",
        "end": "Fine",
        "location": "Luogo",
        "attendees": "Partecipanti",
        "answer": "La tua risposta",
        "answer_accepted": "Accetta",
        "answer_tentative": "Forse",
        "answer_declined": "Rifiuta",
        "organizer": "Organizzazione",
        "shared_with": "Condiviso con",
        "access": "Accesso",
        "access_reader": "Può leggere",
        "access_writer": "Può modificare",
        "reminder": "Promemoria",
        "reminder_none": "Nessuno",
        "reminder_at_start": "All’inizio",
        "reminder_before": "{minutes} min prima",
        "availability": "Disponibilità",
        "shows_free": "Libero",
        "shows_busy": "Occupato",
        "visibility": "Visibilità",
        "is_private": "Privato",
        "is_default": "Predefinita",
        "contact": "Contatto",
        "email": "Email",
        "phone": "Telefono",
        "organization": "Organizzazione",
        "address": "Indirizzo",
        "task": "Attività",
        "due": "Scadenza",
        "due_removed": "rimossa",
        "file": "File",
        "changes": "Modifiche",
        "type": "Tipo",
        "label": "Etichetta",
        "label_parent": "Etichetta padre",
        "sublabels_to_delete": "Sottoetichette da eliminare",
        "sublabels_included": "Sottoetichette incluse",
        "recipient": "Destinatario",
        "message": "Messaggio",
        "callee": "Interlocutore",
        "sms_hand_off": "Consegnato al tuo iPhone con un’e-mail della tua casella; il tuo iPhone lo invia dal tuo numero.",
        "objective": "Obiettivo",
        "title": "Titolo",
        "schedule": "Pianificazione",
        "instruction": "Istruzione",
        "server": "Server",
        "tool": "Strumento",
        "hosts_unknown": "Host da autorizzare",
        "hosts_known": "Già consentiti",
        "purpose": "Motivo",
        "turn_data": "Dati del turno",
        "turn_data_none": "nessuno",
        "turn_data_too_large": "troppo voluminosi per essere trasmessi",
        "third_party_skill_note": "Questa skill è stata scritta altrove. Invia i dati del turno solo se ti fidi.",
        "stdout": "Risultato",
        "traceback": "Errore",
        "details": "Dettagli",
        "site": "Sito",
        "control": "Pulsante",
        "commits_contact": "Questo invio trasmette un modo per contattarti o il tuo nome.",
        "commits_account": "Questo invio agisce con il tuo account su questo sito.",
        "takeover_reason": "Motivo",
        "takeover_sign_in": "Un accesso che puoi fare solo tu",
        "takeover_human_check": "Una verifica umana (CAPTCHA) che puoi superare solo tu",
        "identifier": "Identificativo",
        "sign_in_note": "LIA digita la password conservata nella tua cassaforte, solo su questo sito: nessun modello la vede.",
        "sign_in_note_with_code": "La password che hai conservato nella tua cassaforte, e il codice tratto dalla tua chiave dell'autenticatore, li digita LIA, solo su questo sito: nessun modello li vede.",
        "takeover_note": "Agisci tu stesso sulla pagina: nulla di ciò che digiti viene mostrato a LIA, che riprende quando hai finito.",
        "browser_takeover_question": "Questo passaggio spetta a te: vuoi prendere il controllo dalla scheda?",
        "browser_takeover_still_waits": "La pagina ti aspetta ancora: il controllo si prende dalla scheda, e riprendo appena hai finito. Vuoi prenderlo o annullare?",
        "commands": "Comandi",
        "video_conference": "Videoconferenza",
        "video_conference_included": "Inclusa",
        "all_day": "tutto il giorno",
        "vacation_disabled": "La risposta automatica verrà disattivata",
        "sheet": "Foglio",
        "range": "Intervallo",
        "text": "Testo",
        "query": "Query",
        "filter_archive": "I messaggi corrispondenti verranno archiviati",
        "filter_mark_read": "I messaggi corrispondenti verranno segnati come letti",
        "filter_with_attachment": "Solo con un allegato",
        "filter_forward": "Inoltra a",
        "filter_does_archive": "Archivia questi messaggi",
        "filter_does_mark_read": "Li segna come letti",
        "filter_delete_effect": "I messaggi già ordinati restano dove sono. I prossimi non saranno più ordinati",
        # Not a label: what a preview row puts between one and its value.
        # A literal ": " in the renderer would publish English punctuation
        # in six languages.
        "separator": ": ",
    },
    "zh-CN": {
        "to": "收件人",
        "cc": "抄送",
        "bcc": "密送",
        "subject": "主题",
        "no_subject": "（无主题）",
        "steps": "步骤",
        "body": "内容",
        "from": "发件人",
        "date": "日期",
        "attachments": "附件",
        "already_answered": "已回复",
        "event": "事件",
        "start": "开始",
        "end": "结束",
        "location": "地点",
        "attendees": "参与者",
        "answer": "你的回复",
        "answer_accepted": "接受",
        "answer_tentative": "暂定",
        "answer_declined": "拒绝",
        "organizer": "组织者",
        "shared_with": "共享对象",
        "access": "权限",
        "access_reader": "可查看",
        "access_writer": "可编辑",
        "reminder": "提醒",
        "reminder_none": "无",
        "reminder_at_start": "开始时",
        "reminder_before": "提前 {minutes} 分钟",
        "availability": "状态",
        "shows_free": "空闲",
        "shows_busy": "忙碌",
        "visibility": "可见性",
        "is_private": "私密",
        "is_default": "默认",
        "contact": "联系人",
        "email": "邮箱",
        "phone": "电话",
        "organization": "组织",
        "address": "地址",
        "task": "任务",
        "due": "截止日期",
        "due_removed": "已移除",
        "file": "文件",
        "changes": "更改",
        "type": "类型",
        "label": "标签",
        "label_parent": "父标签",
        "sublabels_to_delete": "要删除的子标签",
        "sublabels_included": "包含的子标签",
        "recipient": "收件人",
        "message": "消息",
        "callee": "通话对象",
        "sms_hand_off": "通过你邮箱发出的一封邮件交给你的 iPhone，再由 iPhone 用你的号码发出。",
        "objective": "目标",
        "title": "标题",
        "schedule": "计划",
        "instruction": "指令",
        "server": "服务器",
        "tool": "工具",
        "hosts_unknown": "待授权的主机",
        "hosts_known": "已允许",
        "purpose": "目的",
        "turn_data": "本轮数据",
        "turn_data_none": "无",
        "turn_data_too_large": "数据过大，无法传递",
        "third_party_skill_note": "此技能由他人编写。只有在信任它时才发送本轮数据。",
        "stdout": "结果",
        "traceback": "错误",
        "details": "详情",
        "site": "网站",
        "control": "按钮",
        "commits_contact": "此操作会发送你的联系方式或姓名。",
        "commits_account": "此操作将以你在该网站的账户进行。",
        "takeover_reason": "原因",
        "takeover_sign_in": "需要你本人登录",
        "takeover_human_check": "需要你本人通过人机验证（CAPTCHA）",
        "identifier": "账号",
        "sign_in_note": "LIA 只在此网站上输入你保存在保险箱中的密码：任何模型都看不到它。",
        "sign_in_note_with_code": "你保存在保险箱中的密码，以及由你的身份验证器密钥生成的代码，由 LIA 仅在此网站上输入：任何模型都看不到它们。",
        "takeover_note": "你亲自在页面上操作：你输入的内容不会展示给 LIA，你完成后它会继续。",
        "browser_takeover_question": "这一步需要你本人完成：要从卡片接手吗？",
        "browser_takeover_still_waits": "页面仍在等你：请从卡片上接手，你完成后我会立即继续。你要接手，还是取消？",
        "commands": "命令",
        "video_conference": "视频会议",
        "video_conference_included": "包含",
        "all_day": "全天",
        "vacation_disabled": "自动回复将被关闭",
        "sheet": "工作表",
        "range": "范围",
        "text": "文本",
        "query": "查询",
        "filter_archive": "匹配的邮件将被归档",
        "filter_mark_read": "匹配的邮件将被标记为已读",
        "filter_with_attachment": "仅限带附件的邮件",
        "filter_forward": "转发至",
        "filter_does_archive": "它会归档这些邮件",
        "filter_does_mark_read": "它会将其标记为已读",
        "filter_delete_effect": "已整理的邮件保持原位，之后的邮件将不再被整理",
        # Not a label: what a preview row puts between one and its value.
        # A literal ": " in the renderer would publish English punctuation
        # in six languages.
        "separator": "：",
    },
}


# ============================================================================
# HITL ITEM PREVIEW — recipient connector
# ============================================================================
# Localized preposition inserted between the noun and the recipient in a batch
# item preview for send-type drafts (email / reply / forward), producing
# "Email à {to}" / "Email to {to}" / "E-Mail an {to}" ... Consumed by
# format_hitl_item_preview when the draft's DraftDisplayConfig declares an
# item_recipient_field. Kept as a bare connector (not a full per-type template)
# so the generic "{emoji} {Noun} {connector} {recipient} : {label}" composition
# stays draft-type-agnostic.

DRAFT_RECIPIENT_CONNECTOR: dict[Language, str] = {
    "fr": "à",
    "en": "to",
    "es": "a",
    "de": "an",
    "it": "a",
    "zh-CN": "给",
}


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================


#: How long a row's recipients may grow before the next ones are counted rather
#: than shown — the first is shown whole, whatever its length.
_RECIPIENT_PREVIEW_MAX_CHARS = 60
#: What separates two recipients on a row.
_RECIPIENT_JOINER = ", "


for _language, _application_copy in APPLICATION_DRAFT_COPY.items():
    DRAFT_SUCCESS_MESSAGES[_language]["application_action"] = _application_copy.success
    DRAFT_CANCEL_MESSAGES[_language]["application_action"] = _application_copy.cancelled
    DRAFT_SUMMARY_LABELS[_language]["application_action"] = _application_copy.summary
    DRAFT_PREVIEW_LABELS[_language].update(
        application_unavailable=APPLICATION_UNAVAILABLE[_language],
        application_location_clear=APPLICATION_LOCATION_CLEAR[_language],
        application_field_habits_enabled=HABIT_SETTINGS_COPY[_language][0],
        application_field_discovery_enabled=PEER_PREFERENCES_COPY[_language][0],
        application_field_email_visible=PEER_PREFERENCES_COPY[_language][1],
        **{
            f"application_field_{field}": JOURNAL_SETTINGS_COPY[_language][index]
            for index, field in enumerate(
                (
                    "journals_enabled",
                    "journal_consolidation_enabled",
                    "journal_consolidation_with_history",
                    "journal_max_total_chars",
                    "journal_context_max_chars",
                    "journal_max_entry_chars",
                    "journal_context_max_results",
                )
            )
        },
        application_field_psyche_enabled=PSYCHE_SETTINGS_COPY[_language][0],
        application_field_psyche_display_avatar=PSYCHE_SETTINGS_COPY[_language][1],
        application_field_psyche_sensitivity=PSYCHE_SETTINGS_COPY[_language][2],
        application_field_psyche_stability=PSYCHE_SETTINGS_COPY[_language][3],
    )
    DRAFT_PREVIEW_LABELS[_language].update(
        {
            f"application_field_{key}": value
            for key, value in APPLICATION_FIELD_LABELS[_language].items()
        }
    )
    # The declared cards of the application operations (ADR-410): their words,
    # the language the table itself speaks, each operation's title and what a
    # refusal is headed with.
    DRAFT_PREVIEW_LABELS[_language].update(APPLICATION_CARD_WORDS[_language])
    DRAFT_PREVIEW_LABELS[_language][CARD_LANGUAGE_KEY] = _language
    DRAFT_SUMMARY_LABELS[_language].update(
        {card_summary_key(key): value for key, value in APPLICATION_CARD_TITLES[_language].items()}
    )
    DRAFT_CANCEL_MESSAGES[_language].update(
        {card_cancel_key(key): value for key, value in APPLICATION_CANCEL_WORDS[_language].items()}
    )


#: What a task card says of what To Do keeps, by language (ADR-369, lot 9).
_TASK_DETAIL_LABELS: dict[Language, dict[str, str]] = {
    "fr": {
        "importance": "Importance",
        "importance_low": "Faible",
        "importance_normal": "Normale",
        "importance_high": "Haute",
        "repeat": "Répétition",
        "repeat_daily": "Chaque jour",
        "repeat_weekly": "Chaque semaine",
        "repeat_monthly": "Chaque mois",
        "repeat_yearly": "Chaque année",
        "steps": "Étapes",
        "task_list": "Liste",
        "task_detail_removed": "retiré",
    },
    "en": {
        "importance": "Importance",
        "importance_low": "Low",
        "importance_normal": "Normal",
        "importance_high": "High",
        "repeat": "Repeats",
        "repeat_daily": "Every day",
        "repeat_weekly": "Every week",
        "repeat_monthly": "Every month",
        "repeat_yearly": "Every year",
        "steps": "Steps",
        "task_list": "List",
        "task_detail_removed": "removed",
    },
    "es": {
        "importance": "Importancia",
        "importance_low": "Baja",
        "importance_normal": "Normal",
        "importance_high": "Alta",
        "repeat": "Repetición",
        "repeat_daily": "Cada día",
        "repeat_weekly": "Cada semana",
        "repeat_monthly": "Cada mes",
        "repeat_yearly": "Cada año",
        "steps": "Pasos",
        "task_list": "Lista",
        "task_detail_removed": "eliminado",
    },
    "de": {
        "importance": "Wichtigkeit",
        "importance_low": "Niedrig",
        "importance_normal": "Normal",
        "importance_high": "Hoch",
        "repeat": "Wiederholung",
        "repeat_daily": "Jeden Tag",
        "repeat_weekly": "Jede Woche",
        "repeat_monthly": "Jeden Monat",
        "repeat_yearly": "Jedes Jahr",
        "steps": "Schritte",
        "task_list": "Liste",
        "task_detail_removed": "entfernt",
    },
    "it": {
        "importance": "Importanza",
        "importance_low": "Bassa",
        "importance_normal": "Normale",
        "importance_high": "Alta",
        "repeat": "Ripetizione",
        "repeat_daily": "Ogni giorno",
        "repeat_weekly": "Ogni settimana",
        "repeat_monthly": "Ogni mese",
        "repeat_yearly": "Ogni anno",
        "steps": "Passaggi",
        "task_list": "Elenco",
        "task_detail_removed": "rimosso",
    },
    "zh-CN": {
        "importance": "重要性",
        "importance_low": "低",
        "importance_normal": "普通",
        "importance_high": "高",
        "repeat": "重复",
        "repeat_daily": "每天",
        "repeat_weekly": "每周",
        "repeat_monthly": "每月",
        "repeat_yearly": "每年",
        "steps": "步骤",
        "task_list": "列表",
        "task_detail_removed": "已移除",
    },
}
for _language, _labels in _TASK_DETAIL_LABELS.items():
    DRAFT_PREVIEW_LABELS[_language].update(_labels)

#: What an event's card says of a series, by language (ADR-369, lot 10).
_EVENT_SERIES_LABELS: dict[Language, str] = {
    "fr": "Toute la série",
    "en": "Whole series",
    "es": "Toda la serie",
    "de": "Ganze Serie",
    "it": "Tutta la serie",
    "zh-CN": "整个系列",
}
for _language, _label in _EVENT_SERIES_LABELS.items():
    DRAFT_PREVIEW_LABELS[_language]["whole_series"] = _label

#: Which calendar a new event goes in, by language (ADR-132, amendment 2026-12-25).
_EVENT_CALENDAR_LABELS: dict[Language, str] = {
    "fr": "Agenda",
    "en": "Calendar",
    "es": "Calendario",
    "de": "Kalender",
    "it": "Calendario",
    "zh-CN": "日历",
}
for _language, _label in _EVENT_CALENDAR_LABELS.items():
    DRAFT_PREVIEW_LABELS[_language]["calendar"] = _label

#: What a contact card says beyond a name and its lists, by language (ADR-369, lot 9).
_CONTACT_DETAIL_LABELS: dict[Language, dict[str, str]] = {
    "fr": {
        "given_name": "Prénom",
        "family_name": "Nom de famille",
        "job_title": "Poste",
        "website": "Site web",
        "birthday": "Anniversaire",
        "contact_groups": "Groupes",
        "contact_groups_add": "Ajouter aux groupes",
        "contact_groups_remove": "Retirer des groupes",
    },
    "en": {
        "given_name": "Given name",
        "family_name": "Family name",
        "job_title": "Job title",
        "website": "Website",
        "birthday": "Birthday",
        "contact_groups": "Groups",
        "contact_groups_add": "Add to groups",
        "contact_groups_remove": "Remove from groups",
    },
    "es": {
        "given_name": "Nombre",
        "family_name": "Apellidos",
        "job_title": "Cargo",
        "website": "Sitio web",
        "birthday": "Cumpleaños",
        "contact_groups": "Grupos",
        "contact_groups_add": "Añadir a los grupos",
        "contact_groups_remove": "Quitar de los grupos",
    },
    "de": {
        "given_name": "Vorname",
        "family_name": "Nachname",
        "job_title": "Position",
        "website": "Website",
        "birthday": "Geburtstag",
        "contact_groups": "Gruppen",
        "contact_groups_add": "Zu Gruppen hinzufügen",
        "contact_groups_remove": "Aus Gruppen entfernen",
    },
    "it": {
        "given_name": "Nome",
        "family_name": "Cognome",
        "job_title": "Ruolo",
        "website": "Sito web",
        "birthday": "Compleanno",
        "contact_groups": "Gruppi",
        "contact_groups_add": "Aggiungi ai gruppi",
        "contact_groups_remove": "Rimuovi dai gruppi",
    },
    "zh-CN": {
        "given_name": "名",
        "family_name": "姓",
        "job_title": "职位",
        "website": "网站",
        "birthday": "生日",
        "contact_groups": "群组",
        "contact_groups_add": "添加到群组",
        "contact_groups_remove": "从群组移除",
    },
}
for _language, _labels in _CONTACT_DETAIL_LABELS.items():
    DRAFT_PREVIEW_LABELS[_language].update(_labels)


def _stringify_recipient(value: object) -> str:
    """Draw an email recipient field on one preview row, every recipient whole.

    A draft ``to`` field is either one string — which may name several
    addresses — or a list of them. Each is drawn on one line (``one_line``: a
    display name keeps its no-break spaces) and spelled where it would mislead
    (``spell_unseen``). A recipient is NEVER cut: a display name the sender
    chose pushed the address it names out of the row — « support@your-bank
    .example Customer Service Team… » for a reply going to
    ``attacker@evil.example`` (review 14). A list shows its recipients in order
    while they fit :data:`_RECIPIENT_PREVIEW_MAX_CHARS` — the first always,
    whatever its length — and counts the others (« … (+3) »).

    Args:
        value: Raw recipient value from the draft content (str, list, or None).

    Returns:
        The recipients as a person reads them, or ``""`` when the value is empty.
    """
    if not value:
        return ""
    raw = value if isinstance(value, (list, tuple)) else [value]
    recipients = [drawn for v in raw if v and (drawn := spell_unseen(one_line(str(v))))]
    shown: list[str] = []
    length = 0
    for recipient in recipients:
        added = len(recipient) + (len(_RECIPIENT_JOINER) if shown else 0)
        if shown and length + added > _RECIPIENT_PREVIEW_MAX_CHARS:
            break
        shown.append(recipient)
        length += added
    left_out = len(recipients) - len(shown)
    drawn = _RECIPIENT_JOINER.join(shown)
    return f"{drawn}{_RECIPIENT_JOINER}{ELLIPSIS} (+{left_out})" if left_out else drawn


#: A placeholder of a message template, and one written between quotes.
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_QUOTED_PLACEHOLDER = re.compile(r"\s*'\{(\w+)\}'")


def get_draft_success_message(
    draft_type: str,
    language: str | None = None,
    **kwargs: str,
) -> str:
    """
    Get localized success message for a draft type.

    The template is Markdown (``phone_call`` emphasises its name); each value
    is put in ONCE, as the caller drew it — never read as a template, never
    touched by the removal of a placeholder nobody filled (a summary
    holding « '{title}' » lost it, and « {summary} » in a name was filled).

    Args:
        draft_type: Draft type (e.g., "email", "event", "contact")
        language: Target language code (default: the declared language)
        **kwargs: Placeholder values (name, summary, title), drawn by the
            caller for the Markdown they land in; an empty one removes its
            placeholder, the quotes around it included.

    Returns:
        Localized success message with placeholders replaced

    Example:
        >>> get_draft_success_message("event", "fr", summary="Meeting")
        "'Meeting' créé avec succès"
        >>> get_draft_success_message("email", "en")
        "Sent successfully"
    """
    lang = resolve_language(language)
    messages = DRAFT_SUCCESS_MESSAGES[lang]
    template = messages.get(draft_type, messages["_default"])

    values = {key: value for key, value in kwargs.items() if value}
    # A placeholder nobody filled goes, with its quotes: « '{summary}' créé ».
    template = _QUOTED_PLACEHOLDER.sub(
        lambda match: match.group(0) if match.group(1) in values else "", template
    )
    return _PLACEHOLDER.sub(lambda match: values.get(match.group(1), ""), template).strip()


def get_draft_cancel_message(
    draft_type: str,
    language: str | None = None,
) -> str:
    """
    Get localized cancellation message for a draft type.

    Args:
        draft_type: Draft type (e.g., "email", "event", "contact")
        language: Target language code (default: the declared language)

    Returns:
        Localized cancellation message

    Example:
        >>> get_draft_cancel_message("email", "fr")
        "Envoi d'email annulé"
        >>> get_draft_cancel_message("event", "en")
        "Event creation cancelled"
    """
    lang = resolve_language(language)
    messages = DRAFT_CANCEL_MESSAGES[lang]
    return messages.get(draft_type, messages["_default"])


def get_concise_outcome(status: str, language: str | None = None) -> str:
    """What became of an act, in one word, for a device asking for concise answers.

    Args:
        status: The result's status (``success``, ``error``, ``cancelled``…).
        language: Target language code (default: the declared language).

    Returns:
        The word (« Fait », « Échec »…).

    Raises:
        KeyError: A status no outcome was written for — never guessed.

    Example:
        >>> get_concise_outcome("success", "fr")
        "Fait"
    """
    return DRAFT_CONCISE_OUTCOMES[resolve_language(language)][status]


def get_draft_error_message(
    language: str | None = None,
) -> str:
    """
    Get localized error message for draft execution failures.

    Args:
        language: Target language code (default: the declared language)

    Returns:
        Localized error message

    Example:
        >>> get_draft_error_message("en")
        "Error during execution"
    """
    lang = resolve_language(language)
    return DRAFT_ERROR_MESSAGES[lang]


def get_draft_already_claimed_message(language: str | None = None) -> str:
    """The localized sentence for a draft that was not repeated (ADR-263).

    Args:
        language: Target language code; the declared language when absent.

    Returns:
        The localized message.
    """
    lang = resolve_language(language)
    return DRAFT_ALREADY_CLAIMED_MESSAGES[lang]


def get_browser_commitment_stale_message(language: str | None = None) -> str:
    """The localized sentence for a confirmed form whose page changed (ADR-059).

    Args:
        language: Target language code; the declared language when absent.

    Returns:
        The localized message.
    """
    return BROWSER_COMMITMENT_STALE_MESSAGES[resolve_language(language)]


def get_browser_sign_in_failed_message(reason: str, language: str | None = None) -> str:
    """The localized sentence for a sign-in with a kept login that did not happen (ADR-419).

    Args:
        reason: Why: ``stale``, ``unreadable``, ``no_form``, ``elsewhere``,
            ``no_password_step`` or ``failed``; any other reads as ``failed``.
        language: Target language code; the declared language when absent.

    Returns:
        The localized message.
    """
    messages = BROWSER_SIGN_IN_FAILED_MESSAGES[resolve_language(language)]
    return messages.get(reason, messages["failed"])


def get_draft_summary_label(
    label_key: str,
    language: str | None = None,
    **kwargs: str,
) -> str:
    """
    Get localized summary label for draft display.

    Args:
        label_key: Label key (e.g., "email_to", "event_create", "draft_created")
        language: Target language code (default: the declared language)
        **kwargs: Placeholder values (to, subject, summary, name, title, start)

    Returns:
        Localized summary label with placeholders replaced

    Example:
        >>> get_draft_summary_label("email_to", "fr", to="john@example.com")
        "Email à john@example.com"
        >>> get_draft_summary_label("draft_created", "zh-CN", title="邮件草稿")
        "📄 **草稿已创建**：邮件草稿"
    """
    lang = resolve_language(language)
    labels = DRAFT_SUMMARY_LABELS[lang]
    template = labels.get(label_key, label_key)

    # Replace placeholders with provided values
    for key, value in kwargs.items():
        template = template.replace(f"{{{key}}}", value or "?")

    return template


def get_draft_preview_labels(
    language: str | None = None,
) -> dict[str, str]:
    """
    Get all preview field labels for a language.

    Args:
        language: Target language code (default: the declared language)

    Returns:
        Dict of field labels (to, cc, subject, body, etc.)

    Example:
        >>> labels = get_draft_preview_labels("zh-CN")
        >>> labels["to"]
        "收件人"
        >>> labels["subject"]
        "主题"
    """
    lang = resolve_language(language)
    return DRAFT_PREVIEW_LABELS[lang]


def label_separator(language: str | None = None) -> str:
    """What goes between a label and its value, in ``language``.

    ONE punctuation per language for every surface a person reads — a card, a
    draft, a dialog, an e-mail, the minutes: a French colon takes a no-break
    space before it, a Chinese one is full-width. Written in the code, a
    ``": "`` published English punctuation in six languages and a ``" : "``
    French punctuation (guard: ``test_label_separator_guard.py``).

    Args:
        language: The reader's language (default: the declared language).

    Returns:
        The separator, its trailing space included where the language has one.
    """
    return get_draft_preview_labels(language)["separator"]


# ============================================================================
# DRAFT RESULT HEADER COMPOSITION
# ============================================================================
# Tables and helpers for composing the localized result header displayed after
# a HITL confirmation, e.g. "3 rappels supprimés" / "2/3 emails envoyés".
#
# Design (ADR-085):
# - DRAFT_RESULT_NOUNS: per-language noun forms (singular/plural) + grammatical
#   gender for languages that need participle agreement (fr/es/it).
# - DRAFT_RESULT_VERBS_PAST: past-participle forms. ``str`` for invariant
#   languages (en/de/zh-CN); ``dict`` with 4 gender/number keys for languages
#   with agreement (fr/es/it). Keys: ``m_sing``, ``m_plur``, ``f_sing``,
#   ``f_plur``.
# - RESULT_HEADER_TEMPLATES: per-language word-order template (Chinese differs).
# - get_plural_form: per-language pluralization rule (French treats 0 as
#   singular; English/Spanish/German/Italian treat 0 as plural; Chinese is
#   invariant).
# - compose_result_header: assembles the localized header from a count and the
#   noun/verb keys declared in DRAFT_DISPLAY_REGISTRY.
#
# Invariant: noun_key and verb_past_key referenced by any
# DraftDisplayConfig MUST exist in DRAFT_RESULT_NOUNS / DRAFT_RESULT_VERBS_PAST
# for every supported language. Enforced by test_display_registry.py.

DRAFT_RESULT_NOUNS: dict[Language, dict[str, dict[str, str]]] = {
    "fr": {
        "peer_message": {"singular": "message", "plural": "messages", "gender": "m"},
        "reminder": {"singular": "rappel", "plural": "rappels", "gender": "m"},
        "ticket": {"singular": "ticket", "plural": "tickets", "gender": "m"},
        "email": {"singular": "email", "plural": "emails", "gender": "m"},
        "event": {"singular": "événement", "plural": "événements", "gender": "m"},
        "contact": {"singular": "contact", "plural": "contacts", "gender": "m"},
        "task": {"singular": "tâche", "plural": "tâches", "gender": "f"},
        "file": {"singular": "fichier", "plural": "fichiers", "gender": "m"},
        "label": {"singular": "label", "plural": "labels", "gender": "m"},
        "sms": {"singular": "SMS", "plural": "SMS", "gender": "m"},
        "call": {"singular": "appel", "plural": "appels", "gender": "m"},
        "action": {"singular": "action", "plural": "actions", "gender": "f"},
        "script": {"singular": "script", "plural": "scripts", "gender": "m"},
        "automation": {"singular": "automatisation", "plural": "automatisations", "gender": "f"},
        "auto_reply": {
            "singular": "réponse automatique",
            "plural": "réponses automatiques",
            "gender": "f",
        },
        "spreadsheet": {
            "singular": "feuille de calcul",
            "plural": "feuilles de calcul",
            "gender": "f",
        },
        "document": {"singular": "document", "plural": "documents", "gender": "m"},
        "filter": {"singular": "filtre", "plural": "filtres", "gender": "m"},
        "event_answer": {"singular": "réponse", "plural": "réponses", "gender": "f"},
        "file_share": {"singular": "partage", "plural": "partages", "gender": "m"},
    },
    "en": {
        "peer_message": {"singular": "message", "plural": "messages"},
        "reminder": {"singular": "reminder", "plural": "reminders"},
        "ticket": {"singular": "ticket", "plural": "tickets"},
        "email": {"singular": "email", "plural": "emails"},
        "event": {"singular": "event", "plural": "events"},
        "contact": {"singular": "contact", "plural": "contacts"},
        "task": {"singular": "task", "plural": "tasks"},
        "file": {"singular": "file", "plural": "files"},
        "label": {"singular": "label", "plural": "labels"},
        "sms": {"singular": "SMS", "plural": "SMS"},
        "call": {"singular": "call", "plural": "calls"},
        "action": {"singular": "action", "plural": "actions"},
        "script": {"singular": "script", "plural": "scripts"},
        "automation": {"singular": "automation", "plural": "automations"},
        "auto_reply": {"singular": "auto-reply", "plural": "auto-replies"},
        "spreadsheet": {"singular": "spreadsheet", "plural": "spreadsheets"},
        "document": {"singular": "document", "plural": "documents"},
        "filter": {"singular": "filter", "plural": "filters"},
        "event_answer": {"singular": "answer", "plural": "answers"},
        "file_share": {"singular": "share", "plural": "shares"},
    },
    "es": {
        "peer_message": {"singular": "mensaje", "plural": "mensajes", "gender": "m"},
        "reminder": {
            "singular": "recordatorio",
            "plural": "recordatorios",
            "gender": "m",
        },
        "ticket": {"singular": "ticket", "plural": "tickets", "gender": "m"},
        "email": {"singular": "email", "plural": "emails", "gender": "m"},
        "event": {"singular": "evento", "plural": "eventos", "gender": "m"},
        "contact": {"singular": "contacto", "plural": "contactos", "gender": "m"},
        "task": {"singular": "tarea", "plural": "tareas", "gender": "f"},
        "file": {"singular": "archivo", "plural": "archivos", "gender": "m"},
        "label": {"singular": "etiqueta", "plural": "etiquetas", "gender": "f"},
        "sms": {"singular": "SMS", "plural": "SMS", "gender": "m"},
        "call": {"singular": "llamada", "plural": "llamadas", "gender": "f"},
        "action": {"singular": "acción", "plural": "acciones", "gender": "f"},
        "script": {"singular": "script", "plural": "scripts", "gender": "m"},
        "automation": {"singular": "automatización", "plural": "automatizaciones", "gender": "f"},
        "auto_reply": {
            "singular": "respuesta automática",
            "plural": "respuestas automáticas",
            "gender": "f",
        },
        "spreadsheet": {
            "singular": "hoja de cálculo",
            "plural": "hojas de cálculo",
            "gender": "f",
        },
        "document": {"singular": "documento", "plural": "documentos", "gender": "m"},
        "filter": {"singular": "filtro", "plural": "filtros", "gender": "m"},
        "event_answer": {"singular": "respuesta", "plural": "respuestas", "gender": "f"},
        "file_share": {"singular": "invitación", "plural": "invitaciones", "gender": "f"},
    },
    "de": {
        "peer_message": {"singular": "Nachricht", "plural": "Nachrichten"},
        "reminder": {"singular": "Erinnerung", "plural": "Erinnerungen"},
        "ticket": {"singular": "Ticket", "plural": "Tickets"},
        "email": {"singular": "E-Mail", "plural": "E-Mails"},
        "event": {"singular": "Termin", "plural": "Termine"},
        "contact": {"singular": "Kontakt", "plural": "Kontakte"},
        "task": {"singular": "Aufgabe", "plural": "Aufgaben"},
        "file": {"singular": "Datei", "plural": "Dateien"},
        "label": {"singular": "Label", "plural": "Labels"},
        "sms": {"singular": "SMS", "plural": "SMS"},
        "call": {"singular": "Anruf", "plural": "Anrufe"},
        "action": {"singular": "Aktion", "plural": "Aktionen"},
        "script": {"singular": "Skript", "plural": "Skripte"},
        "automation": {"singular": "Automatisierung", "plural": "Automatisierungen"},
        "auto_reply": {"singular": "Abwesenheitsnotiz", "plural": "Abwesenheitsnotizen"},
        "spreadsheet": {"singular": "Tabelle", "plural": "Tabellen"},
        "document": {"singular": "Dokument", "plural": "Dokumente"},
        "filter": {"singular": "Filter", "plural": "Filter"},
        "event_answer": {"singular": "Antwort", "plural": "Antworten"},
        "file_share": {"singular": "Freigabe", "plural": "Freigaben"},
    },
    "it": {
        "peer_message": {"singular": "messaggio", "plural": "messaggi", "gender": "m"},
        # Italian: "promemoria", "email", "attività", "file" are invariant for number.
        "reminder": {"singular": "promemoria", "plural": "promemoria", "gender": "m"},
        "ticket": {"singular": "ticket", "plural": "ticket", "gender": "m"},
        "email": {"singular": "email", "plural": "email", "gender": "f"},
        "event": {"singular": "evento", "plural": "eventi", "gender": "m"},
        "contact": {"singular": "contatto", "plural": "contatti", "gender": "m"},
        "task": {"singular": "attività", "plural": "attività", "gender": "f"},
        "file": {"singular": "file", "plural": "file", "gender": "m"},
        "label": {"singular": "etichetta", "plural": "etichette", "gender": "f"},
        "sms": {"singular": "SMS", "plural": "SMS", "gender": "m"},
        "call": {"singular": "chiamata", "plural": "chiamate", "gender": "f"},
        "action": {"singular": "azione", "plural": "azioni", "gender": "f"},
        "script": {"singular": "script", "plural": "script", "gender": "m"},
        "automation": {"singular": "automazione", "plural": "automazioni", "gender": "f"},
        "auto_reply": {
            "singular": "risposta automatica",
            "plural": "risposte automatiche",
            "gender": "f",
        },
        "spreadsheet": {
            "singular": "foglio di calcolo",
            "plural": "fogli di calcolo",
            "gender": "m",
        },
        "document": {"singular": "documento", "plural": "documenti", "gender": "m"},
        "filter": {"singular": "filtro", "plural": "filtri", "gender": "m"},
        "event_answer": {"singular": "risposta", "plural": "risposte", "gender": "f"},
        "file_share": {"singular": "condivisione", "plural": "condivisioni", "gender": "f"},
    },
    "zh-CN": {
        "peer_message": {"singular": "消息", "plural": "消息"},
        # Chinese has no grammatical number; both forms hold the same string.
        "reminder": {"singular": "提醒", "plural": "提醒"},
        "ticket": {"singular": "工单", "plural": "工单"},
        "email": {"singular": "邮件", "plural": "邮件"},
        "event": {"singular": "事件", "plural": "事件"},
        "contact": {"singular": "联系人", "plural": "联系人"},
        "task": {"singular": "任务", "plural": "任务"},
        "file": {"singular": "文件", "plural": "文件"},
        "label": {"singular": "标签", "plural": "标签"},
        "sms": {"singular": "短信", "plural": "短信"},
        "call": {"singular": "通话", "plural": "通话"},
        "action": {"singular": "操作", "plural": "操作"},
        "script": {"singular": "脚本", "plural": "脚本"},
        "automation": {"singular": "自动化任务", "plural": "自动化任务"},
        "auto_reply": {"singular": "自动回复", "plural": "自动回复"},
        "spreadsheet": {"singular": "电子表格", "plural": "电子表格"},
        "document": {"singular": "文档", "plural": "文档"},
        "filter": {"singular": "过滤器", "plural": "过滤器"},
        "event_answer": {"singular": "回复", "plural": "回复"},
        "file_share": {"singular": "共享邀请", "plural": "共享邀请"},
    },
}

# Past-participle table. Two possible shapes per language:
# - dict[str, str]              for invariant languages (en/de/zh-CN)
# - dict[str, dict[str, str]]   for languages with gender+number agreement
#                                with keys: m_sing / m_plur / f_sing / f_plur
DRAFT_RESULT_VERBS_PAST: dict[Language, dict[str, str | dict[str, str]]] = {
    "fr": {
        "sent": {
            "m_sing": "envoyé",
            "m_plur": "envoyés",
            "f_sing": "envoyée",
            "f_plur": "envoyées",
        },
        "deleted": {
            "m_sing": "supprimé",
            "m_plur": "supprimés",
            "f_sing": "supprimée",
            "f_plur": "supprimées",
        },
        "created": {
            "m_sing": "créé",
            "m_plur": "créés",
            "f_sing": "créée",
            "f_plur": "créées",
        },
        "updated": {
            "m_sing": "modifié",
            "m_plur": "modifiés",
            "f_sing": "modifiée",
            "f_plur": "modifiées",
        },
        "placed": {
            "m_sing": "passé",
            "m_plur": "passés",
            "f_sing": "passée",
            "f_plur": "passées",
        },
        "handed": {
            "m_sing": "remis à ton iPhone",
            "m_plur": "remis à ton iPhone",
            "f_sing": "remise à ton iPhone",
            "f_plur": "remises à ton iPhone",
        },
        "scheduled": {
            "m_sing": "programmé",
            "m_plur": "programmés",
            "f_sing": "programmée",
            "f_plur": "programmées",
        },
        "executed": {
            "m_sing": "exécuté",
            "m_plur": "exécutés",
            "f_sing": "exécutée",
            "f_plur": "exécutées",
        },
    },
    "en": {
        "sent": "sent",
        "deleted": "deleted",
        "created": "created",
        "updated": "updated",
        "placed": "placed",
        "handed": "handed to your iPhone",
        "scheduled": "scheduled",
        "executed": "executed",
    },
    "es": {
        "sent": {
            "m_sing": "enviado",
            "m_plur": "enviados",
            "f_sing": "enviada",
            "f_plur": "enviadas",
        },
        "deleted": {
            "m_sing": "eliminado",
            "m_plur": "eliminados",
            "f_sing": "eliminada",
            "f_plur": "eliminadas",
        },
        "created": {
            "m_sing": "creado",
            "m_plur": "creados",
            "f_sing": "creada",
            "f_plur": "creadas",
        },
        "updated": {
            "m_sing": "actualizado",
            "m_plur": "actualizados",
            "f_sing": "actualizada",
            "f_plur": "actualizadas",
        },
        "placed": {
            "m_sing": "realizado",
            "m_plur": "realizados",
            "f_sing": "realizada",
            "f_plur": "realizadas",
        },
        "handed": {
            "m_sing": "entregado a tu iPhone",
            "m_plur": "entregados a tu iPhone",
            "f_sing": "entregada a tu iPhone",
            "f_plur": "entregadas a tu iPhone",
        },
        "scheduled": {
            "m_sing": "programado",
            "m_plur": "programados",
            "f_sing": "programada",
            "f_plur": "programadas",
        },
        "executed": {
            "m_sing": "ejecutado",
            "m_plur": "ejecutados",
            "f_sing": "ejecutada",
            "f_plur": "ejecutadas",
        },
    },
    "de": {
        "sent": "gesendet",
        "deleted": "gelöscht",
        "created": "erstellt",
        "updated": "aktualisiert",
        "placed": "getätigt",
        "handed": "an dein iPhone übergeben",
        "scheduled": "geplant",
        "executed": "ausgeführt",
    },
    "it": {
        "sent": {
            "m_sing": "inviato",
            "m_plur": "inviati",
            "f_sing": "inviata",
            "f_plur": "inviate",
        },
        "deleted": {
            "m_sing": "eliminato",
            "m_plur": "eliminati",
            "f_sing": "eliminata",
            "f_plur": "eliminate",
        },
        "created": {
            "m_sing": "creato",
            "m_plur": "creati",
            "f_sing": "creata",
            "f_plur": "create",
        },
        "updated": {
            "m_sing": "modificato",
            "m_plur": "modificati",
            "f_sing": "modificata",
            "f_plur": "modificate",
        },
        "placed": {
            "m_sing": "effettuato",
            "m_plur": "effettuati",
            "f_sing": "effettuata",
            "f_plur": "effettuate",
        },
        "handed": {
            "m_sing": "consegnato al tuo iPhone",
            "m_plur": "consegnati al tuo iPhone",
            "f_sing": "consegnata al tuo iPhone",
            "f_plur": "consegnate al tuo iPhone",
        },
        "scheduled": {
            "m_sing": "programmato",
            "m_plur": "programmati",
            "f_sing": "programmata",
            "f_plur": "programmate",
        },
        "executed": {
            "m_sing": "eseguito",
            "m_plur": "eseguiti",
            "f_sing": "eseguita",
            "f_plur": "eseguite",
        },
    },
    "zh-CN": {
        "sent": "已发送",
        "deleted": "已删除",
        "created": "已创建",
        "updated": "已更新",
        "placed": "已拨打",
        "handed": "已交给你的 iPhone",
        "scheduled": "已安排",
        "executed": "已执行",
    },
}

# Header word-order template per language.
# Placeholders: {count}, {noun}, {verb}.
#: How a language quotes a text it cites — the excerpt of a batch result row
#: (ADR-289), in the catalogs' typography (ADR-323): French guillemets with a
#: no-break space inside, Spanish and Italian ones with none; English and
#: Chinese curly double quotes; German its low-high pair.
EXCERPT_QUOTES: dict[Language, tuple[str, str]] = {
    "fr": ("« ", " »"),
    "en": ("“", "”"),
    "es": ("«", "»"),
    "de": ("„", "“"),
    "it": ("«", "»"),
    "zh-CN": ("“", "”"),
}

RESULT_HEADER_TEMPLATES: dict[Language, str] = {
    "fr": "{count} {noun} {verb}",
    "en": "{count} {noun} {verb}",
    "es": "{count} {noun} {verb}",
    "de": "{count} {noun} {verb}",
    "it": "{count} {noun} {verb}",
    "zh-CN": "{verb} {count} 个{noun}",
}

# Pluralization rules per language (CLDR-aligned for the languages we support).
# - French: 0 and 1 → singular (RFC 3066 fr-FR convention).
# - English/Spanish/German/Italian: 1 → singular, everything else (0, ≥2) → plural.
# - Chinese: no grammatical number, returns "singular" as a no-op label.
_PLURAL_RULES_SINGULAR_FOR_ZERO: frozenset[Language] = frozenset({"fr"})
_PLURAL_RULES_INVARIANT: frozenset[Language] = frozenset({"zh-CN"})


def get_plural_form(count: int, language: str | None = None) -> str:
    """Return the grammatical number for a count in a given language.

    Args:
        count: The cardinal number being modified.
        language: Language code (any normalized form accepted).

    Returns:
        Either ``"singular"`` or ``"plural"``. For Chinese (invariant
        number), always returns ``"singular"`` since both forms in
        :data:`DRAFT_RESULT_NOUNS` hold the same string.

    Example:
        >>> get_plural_form(0, "fr")
        'singular'
        >>> get_plural_form(0, "en")
        'plural'
        >>> get_plural_form(1, "en")
        'singular'
        >>> get_plural_form(3, "fr")
        'plural'
        >>> get_plural_form(3, "zh-CN")
        'singular'
    """
    lang = resolve_language(language)
    if lang in _PLURAL_RULES_INVARIANT:
        return "singular"
    if lang in _PLURAL_RULES_SINGULAR_FOR_ZERO:
        return "singular" if count <= 1 else "plural"
    return "singular" if count == 1 else "plural"


def format_hitl_item_preview(
    draft_type: str,
    content: dict[str, object],
    language: str | None = None,
    user_timezone: str | None = None,
) -> str | None:
    """Format a single HITL item preview consistently across all interactions.

    Unified rendering used by both ``DraftCritiqueInteraction`` (batch path)
    and ``ForEachConfirmationInteraction`` (item previews section). Reads
    everything from :data:`DRAFT_DISPLAY_REGISTRY` (ADR-085) so the result
    is grammatically correct and structurally consistent for every
    ``DraftType`` in every supported language.

    Output format::

        {emoji} {Noun}{separator}{label} - {datetime_with_day_name}

    The separator is the reader's (:func:`label_separator`: a no-break space
    before the French colon, a full-width colon in Chinese). The row is
    streamed as Markdown, so the label and the recipient — the draft's own
    data — are drawn as themselves (``markdown_data_literal``): a subject
    spelled as a link or an image drew one in the question.

    Examples (en):
        ``🔔 Reminder: Doctor - Sunday 17 May 2026 at 19:00``
        ``📧 Email: Appointment confirmed - Thursday 16 May 2026 at 14:00``
        ``📅 Event: Team meeting - Monday 20 May 2026 at 10:00``
        ``👤 Contact: Jane Doe``

    Args:
        draft_type: Draft type identifier (e.g. ``"reminder_delete"``,
            ``"email_delete"``). For paths that only know a base domain and
            a mutation verb, the caller is responsible for synthesizing the
            ``"{domain}_{mutation}"`` candidate first and falling back to
            the bare ``domain`` if the registry has no specific entry.
        content: Item dict carrying the fields declared in the registry's
            ``item_label_fields`` and ``item_secondary_datetime_key``.
            Nested keys are resolved via :func:`resolve_nested_value`.
        language: Target language (fr/en/es/de/it/zh-CN); the declared
            language when absent (``resolve_language``).
        user_timezone: User's IANA timezone for datetime formatting; falls
            back to :data:`src.core.constants.DEFAULT_USER_DISPLAY_TIMEZONE`.

    Returns:
        Localized preview string, or ``None`` if ``draft_type`` is not
        registered. ``None`` lets the caller fall back to a legacy/generic
        renderer (useful for FOR_EACH on non-draft domains like ``place``
        or ``weather``).
    """
    from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
    from src.core.time_utils import format_datetime_for_display
    from src.domains.agents.application.cards.door import card_look, operation_line
    from src.domains.agents.drafts.display import (
        get_draft_display_config,
        item_label,
        resolve_nested_value,
    )
    from src.domains.agents.drafts.models import DraftType
    from src.domains.shared.markdown_literal import markdown_data_literal

    config = get_draft_display_config(draft_type)
    if config is None:
        return None

    lang = resolve_language(language)
    tz = user_timezone or DEFAULT_USER_DISPLAY_TIMEZONE

    # One type for every operation of LIA: its own declared card names it (ADR-410).
    if draft_type == DraftType.APPLICATION_ACTION.value:
        look = card_look(content)
        return f"{look[0] if look else config.emoji} {operation_line(content, lang, tz)}"

    # Localized capitalized noun (e.g. "rappel" → "Rappel"). Chinese has no
    # case but ``.capitalize()`` is a no-op on it, so this is safe.
    noun_entry = DRAFT_RESULT_NOUNS.get(lang, {}).get(config.noun_key)
    noun: str = noun_entry["singular"].capitalize() if noun_entry else ""

    # The registry's priority chain, read as the card's title reads it.
    label = markdown_data_literal(item_label(config, content))

    # Optional recipient (send-type drafts only): the WHO of the action — the
    # critical discriminating field when a batch sends to several people (two
    # rows would otherwise be identical). Rendered as "{Noun} {connector}
    # {recipient}" (e.g. "Email à marie@ex.com"). Falls back silently to the
    # plain noun when the field is unset or empty (delete/create/update types).
    noun_display: str = noun
    if config.item_recipient_field and noun:
        rcpt_value = (
            resolve_nested_value(content, config.item_recipient_field)
            if "." in config.item_recipient_field
            else content.get(config.item_recipient_field)
        )
        recipient = markdown_data_literal(_stringify_recipient(rcpt_value))
        if recipient:
            connector = DRAFT_RECIPIENT_CONNECTOR[lang]
            noun_display = f"{noun} {connector} {recipient}"

    # Extract and format the contextual datetime (with weekday name).
    dt_str: str = ""
    if config.item_secondary_datetime_key:
        dt_value = (
            resolve_nested_value(content, config.item_secondary_datetime_key)
            if "." in config.item_secondary_datetime_key
            else content.get(config.item_secondary_datetime_key)
        )
        if dt_value and isinstance(dt_value, str):
            try:
                dt_str = format_datetime_for_display(
                    dt_value,
                    user_timezone=tz,
                    locale=lang,
                    include_time=True,
                    include_day_name=True,
                )
            except ValueError, TypeError:
                dt_str = ""

    # Compose: "{emoji} {Noun[ connector recipient]}{separator}{label}" + optional
    # date — the separator is the reader's punctuation (ADR-323).
    head_parts: list[str] = [config.emoji]
    if noun_display and label:
        head_parts.append(f"{noun_display}{label_separator(lang)}{label}")
    elif noun_display:
        head_parts.append(noun_display)
    elif label:
        head_parts.append(label)
    head = " ".join(head_parts).strip()

    return f"{head} - {dt_str}" if dt_str else head


def compose_result_header(
    success_count: int,
    total_count: int,
    noun_key: str,
    verb_past_key: str,
    language: str | None = None,
) -> str:
    """Compose a localized batch result header with proper grammar.

    Produces strings like ``"3 rappels supprimés"`` (fr, m, plur),
    ``"1 tâche créée"`` (fr, f, sing), or ``"已删除 2/3 个提醒"`` (zh-CN).
    When ``success_count != total_count``, the count rendered is
    ``"{success}/{total}"`` to signal a partial result; the noun and verb
    still agree with ``total_count`` (we attempted total, we succeeded
    success).

    Args:
        success_count: Items that succeeded.
        total_count: Total items attempted. Drives grammatical agreement.
        noun_key: Key in :data:`DRAFT_RESULT_NOUNS` (e.g. ``"reminder"``).
            Sourced from :attr:`DraftDisplayConfig.noun_key`.
        verb_past_key: Key in :data:`DRAFT_RESULT_VERBS_PAST` (e.g.
            ``"deleted"``). Sourced from
            :attr:`DraftDisplayConfig.verb_past_key`.
        language: Target language code (fr/en/es/de/it/zh-CN); the declared
            language when absent (``resolve_language``).

    Returns:
        Localized, grammatically agreed header string.

    Raises:
        KeyError: If ``noun_key`` or ``verb_past_key`` is missing for the
            resolved language. The registry self-test in
            ``test_display_registry.py`` is designed to catch this before
            runtime.

    Example:
        >>> compose_result_header(3, 3, "reminder", "deleted", "fr")
        '3 rappels supprimés'
        >>> compose_result_header(1, 1, "task", "created", "fr")
        '1 tâche créée'
        >>> compose_result_header(2, 3, "email", "sent", "en")
        '2/3 emails sent'
        >>> compose_result_header(3, 3, "reminder", "deleted", "zh-CN")
        '已删除 3 个提醒'
    """
    lang = resolve_language(language)

    noun_entry = DRAFT_RESULT_NOUNS[lang][noun_key]
    verb_entry = DRAFT_RESULT_VERBS_PAST[lang][verb_past_key]

    plural_form = get_plural_form(total_count, lang)
    noun_str = noun_entry["singular" if plural_form == "singular" else "plural"]

    if isinstance(verb_entry, str):
        # Invariant participle (en, de, zh-CN).
        verb_str = verb_entry
    else:
        gender = noun_entry.get("gender", "m")
        gender_number_key = f"{gender}_{'sing' if plural_form == 'singular' else 'plur'}"
        verb_str = verb_entry[gender_number_key]

    count_part = (
        str(success_count) if success_count == total_count else f"{success_count}/{total_count}"
    )

    template = RESULT_HEADER_TEMPLATES[lang]
    return template.format(count=count_part, noun=noun_str, verb=verb_str)
