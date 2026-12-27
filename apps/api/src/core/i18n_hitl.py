"""
Internationalization (i18n) for HITL interactions.

Centralized translations for all Human-In-The-Loop interaction types:
- Clarification: Semantic validation clarification questions
- Draft Critique: Draft review before execution (email, event, contact, task)
- Plan Approval: Plan-level approval questions
- Tool Confirmation: Tool-level confirmation questions

All 6 supported languages: fr, en, es, de, it, zh-CN

Usage:
    from src.core.i18n_hitl import HitlMessages

    # Get fallback message
    msg = HitlMessages.get_fallback(HitlMessageType.CLARIFICATION, "fr")

    # Get clarification header
    header = HitlMessages.get_clarification_header("zh-CN")

Created: 2025-12-06
"""

from enum import Enum, StrEnum

from src.core.i18n import SUPPORTED_LANGUAGES, resolve_language


class HitlMessageType(str, Enum):
    """HITL interaction message types."""

    CLARIFICATION = "clarification"
    DRAFT_CRITIQUE = "draft_critique"
    PLAN_APPROVAL = "plan_approval"
    TOOL_CONFIRMATION = "tool_confirmation"
    ENTITY_DISAMBIGUATION = "entity_disambiguation"
    DESTRUCTIVE_CONFIRM = "destructive_confirm"
    FOR_EACH_CONFIRMATION = "for_each_confirmation"  # Bulk mutation confirmation


# =============================================================================
# FALLBACK MESSAGES - Static messages when LLM streaming fails
# =============================================================================

_FALLBACK_MESSAGES: dict[HitlMessageType, dict[str, str]] = {
    HitlMessageType.CLARIFICATION: {
        "fr": "J'ai besoin de clarifications pour mieux comprendre ta demande. Peux-tu préciser ?",
        "en": "I need clarification to better understand your request. Can you provide more details?",
        "es": "Necesito aclaraciones para entender mejor tu solicitud. ¿Puedes proporcionar más detalles?",
        "de": "Ich benötige Klarstellungen, um deine Anfrage besser zu verstehen. Kannst du genauer werden?",
        "it": "Ho bisogno di chiarimenti per capire meglio la tua richiesta. Puoi fornire più dettagli?",
        "zh-CN": "我需要更多信息来理解你的请求。你能提供更多细节吗？",
    },
    HitlMessageType.DRAFT_CRITIQUE: {
        "fr": "J'ai préparé une action qui nécessite ta validation. Veux-tu confirmer, modifier ou annuler ?",
        "en": "I've prepared an action that requires your approval. Would you like to confirm, edit, or cancel?",
        "es": "He preparado una acción que requiere tu aprobación. ¿Quieres confirmar, modificar o cancelar?",
        "de": "Ich habe eine Aktion vorbereitet, die deine Genehmigung erfordert. Möchtest du bestätigen, bearbeiten oder abbrechen?",
        "it": "Ho preparato un'azione che richiede la tua approvazione. Vuoi confermare, modificare o annullare?",
        "zh-CN": "我准备了一个需要你确认的操作。你想确认、修改还是取消？",
    },
    HitlMessageType.PLAN_APPROVAL: {
        "fr": "Ce plan nécessite ton approbation. Valides-tu pour continuer ?",
        "en": "This plan requires your approval. Do you confirm to proceed?",
        "es": "Este plan requiere tu aprobación. ¿Confirmas para continuar?",
        "de": "Dieser Plan erfordert deine Genehmigung. Bestätigst du, um fortzufahren?",
        "it": "Questo piano richiede la tua approvazione. Confermi per procedere?",
        "zh-CN": "此计划需要你的批准。你确认继续吗？",
    },
    HitlMessageType.TOOL_CONFIRMATION: {
        "fr": "Cette action nécessite ta confirmation. Dois-je continuer ?",
        "en": "This action requires your confirmation. Should I proceed?",
        "es": "Esta acción requiere tu confirmación. ¿Debo continuar?",
        "de": "Diese Aktion erfordert deine Bestätigung. Soll ich fortfahren?",
        "it": "Questa azione richiede la tua conferma. Devo procedere?",
        "zh-CN": "此操作需要你的确认。我应该继续吗？",
    },
    HitlMessageType.ENTITY_DISAMBIGUATION: {
        "fr": "J'ai trouvé plusieurs correspondances. Peux-tu préciser laquelle tu souhaites ?",
        "en": "I found multiple matches. Can you specify which one you want?",
        "es": "Encontré varias coincidencias. ¿Puedes especificar cuál quieres?",
        "de": "Ich habe mehrere Treffer gefunden. Kannst du angeben, welchen du möchtest?",
        "it": "Ho trovato più corrispondenze. Puoi specificare quale vuoi?",
        "zh-CN": "我找到了多个匹配项。你能指定你想要哪一个吗？",
    },
    HitlMessageType.DESTRUCTIVE_CONFIRM: {
        "fr": "Cette opération affecte plusieurs éléments. Confirmes-tu ?",
        "en": "This operation affects multiple items. Do you confirm?",
        "es": "Esta operación afecta a varios elementos. ¿Confirmas?",
        "de": "Diese Operation betrifft mehrere Elemente. Bestätigst du?",
        "it": "Questa operazione interessa più elementi. Confermi?",
        "zh-CN": "此操作会影响多个项目。确认吗？",
    },
    HitlMessageType.FOR_EACH_CONFIRMATION: {
        "fr": "Cette action va s'appliquer à plusieurs éléments. Confirmes-tu l'exécution ?",
        "en": "This action will apply to multiple items. Do you confirm execution?",
        "es": "Esta acción se aplicará a varios elementos. ¿Confirmas la ejecución?",
        "de": "Diese Aktion wird auf mehrere Elemente angewendet. Bestätigst du die Ausführung?",
        "it": "Questa azione verrà applicata a più elementi. Confermi l'esecuzione?",
        "zh-CN": "此操作将应用于多个项目。确认执行吗？",
    },
}

# =============================================================================
# CLARIFICATION HEADERS - Multi-question headers
# =============================================================================

# ADR-288: a draft asked as one of several opens on its position. ``{index}``
# and ``{total}`` are the 1-based position and the count of the sequence.
_DRAFT_SEQUENCE_POSITION: dict[str, str] = {
    "fr": "**Brouillon {index} sur {total}**",
    "en": "**Draft {index} of {total}**",
    "es": "**Borrador {index} de {total}**",
    "de": "**Entwurf {index} von {total}**",
    "it": "**Bozza {index} di {total}**",
    "zh-CN": "**草稿 {index} / {total}**",
}

# ADR-289: what the turn prepared, read once before the first card of a
# sequence. ``{count}`` is the number of drafts (always 2 or more).
_DRAFT_SEQUENCE_SUMMARY: dict[str, str] = {
    "fr": "**{count} brouillons à relire**",
    "en": "**{count} drafts to review**",
    "es": "**{count} borradores por revisar**",
    "de": "**{count} Entwürfe zur Durchsicht**",
    "it": "**{count} bozze da rivedere**",
    "zh-CN": "**{count} 份草稿待审阅**",
}

_CLARIFICATION_HEADERS: dict[str, str] = {
    "fr": "J'ai besoin de clarifications sur les points suivants :",
    "en": "I need clarification on the following points:",
    "es": "Necesito aclaraciones sobre los siguientes puntos:",
    "de": "Ich benötige Klarstellungen zu folgenden Punkten:",
    "it": "Ho bisogno di chiarimenti sui seguenti punti:",
    "zh-CN": "我需要以下几点的澄清：",
}

# =============================================================================
# DISAMBIGUATION TEMPLATES - which shown item a description designates (ADR-367)
# =============================================================================

# Header: several of the items the person was shown fit their words.
_DISAMBIGUATION_MULTIPLE_ENTITIES: dict[str, str] = {
    "fr": "Plusieurs éléments affichés correspondent à « {query} » :",
    "en": "Several of the items shown match “{query}”:",
    "es": "Varios de los elementos mostrados coinciden con «{query}»:",
    "de": "Mehrere der angezeigten Elemente passen zu „{query}“:",
    "it": "Più elementi mostrati corrispondono a «{query}»:",
    "zh-CN": "显示的项目中有多个与“{query}”匹配：",
}

# Header: a lookup the plan acts on found several items (ADR-367 amendment).
_DISAMBIGUATION_FOUND_ENTITIES: dict[str, str] = {
    "fr": "J'ai trouvé plusieurs éléments qui peuvent correspondre :",
    "en": "I found several items that could be the one you mean:",
    "es": "Encontré varios elementos que podrían ser el que buscas:",
    "de": "Ich habe mehrere Elemente gefunden, die gemeint sein könnten:",
    "it": "Ho trovato più elementi che potrebbero essere quello che intendi:",
    "zh-CN": "我找到了几个可能符合的项目：",
}

# Opening the question asked a second time, after an answer naming no option.
_DISAMBIGUATION_NOT_UNDERSTOOD: dict[str, str] = {
    "fr": "Je n'ai pas compris lequel tu veux.",
    "en": "I didn't catch which one you mean.",
    "es": "No entendí cuál quieres.",
    "de": "Ich habe nicht verstanden, welches du meinst.",
    "it": "Non ho capito quale intendi.",
    "zh-CN": "我没听明白你指的是哪一个。",
}

#: The words the question suggests for « none of them » and « cancel », per
#: language — each one READ by the answer reader (``context/choice_answer.py``),
#: a test holds both sides equal: the question never invites an answer the code
#: cannot read.
DISAMBIGUATION_ANSWER_WORDS: dict[str, tuple[str, str]] = {
    "fr": ("aucun", "annule"),
    "en": ("none", "cancel"),
    "es": ("ninguno", "cancela"),
    "de": ("keiner", "abbrechen"),
    "it": ("nessuno", "annulla"),
    "zh-CN": ("都不是", "取消"),
}

# Footer: how to answer — a number, « none of them », or cancel.
_DISAMBIGUATION_CHOICE_PROMPT: dict[str, str] = {
    "fr": (
        "\n\nLequel ? Indique son numéro (ex. : 1, 2…), « {none} » si ce n'est aucun "
        "d'eux, ou « {cancel} »."
    ),
    "en": "\n\nWhich one? Give its number (e.g. 1, 2…), “{none}” if it is none of them, or “{cancel}”.",
    "es": (
        "\n\n¿Cuál? Indica su número (p. ej.: 1, 2…), «{none}» si no es ninguno de ellos, "
        "o «{cancel}»."
    ),
    "de": (
        "\n\nWelches? Gib seine Nummer an (z. B. 1, 2 …), „{none}“, wenn es keines davon "
        "ist, oder „{cancel}“."
    ),
    "it": (
        "\n\nQuale? Indica il suo numero (ad es. 1, 2…), «{none}» se non è nessuno di "
        "questi, oppure «{cancel}»."
    ),
    "zh-CN": "\n\n是哪一个？请告诉我它的编号（例如：1、2……），都不对就说“{none}”，或者说“{cancel}”。",
}

# =============================================================================
# FOR_EACH CONFIRM - UI labels for bulk iteration operations
# =============================================================================
# An act is a whole sentence: {items} stands for the count and its noun, and each
# language puts them where its own grammar does (German closes on its verb).

_FOR_EACH_CONFIRM_UI: dict[str, dict[str, str]] = {
    "fr": {
        "title": "Confirmation d'opération en masse",
        "items_suffix": "éléments",
        "items_suffix_one": "élément",
        "confirm_question": "Veux-tu continuer ?",
        "act_send": "Cette action va envoyer {items}.",
        "act_create": "Cette action va créer {items}.",
        "act_update": "Cette action va modifier {items}.",
        "act_delete": "Cette action va supprimer {items}.",
        "act_read": "Cette action va consulter {items}, sans rien modifier.",
        "act_other": "Cette action va affecter {items}.",
        "operations_header": "Opérations",
        "affected_items": "Éléments concernés",
        "and_more": "et {count} autre(s)…",
        "item_date_connector": "le",  # "test le 06 février 2026"
    },
    "en": {
        "title": "Bulk Operation Confirmation",
        "items_suffix": "items",
        "items_suffix_one": "item",
        "confirm_question": "Do you want to continue?",
        "act_send": "This action will send {items}.",
        "act_create": "This action will create {items}.",
        "act_update": "This action will update {items}.",
        "act_delete": "This action will delete {items}.",
        "act_read": "This action will read {items} and change nothing.",
        "act_other": "This action will affect {items}.",
        "operations_header": "Operations",
        "affected_items": "Affected items",
        "and_more": "and {count} more…",
        "item_date_connector": "on",  # "test on February 6, 2026"
    },
    "es": {
        "title": "Confirmación de operación masiva",
        "items_suffix": "elementos",
        "items_suffix_one": "elemento",
        "confirm_question": "¿Quieres continuar?",
        "act_send": "Esta acción va a enviar {items}.",
        "act_create": "Esta acción va a crear {items}.",
        "act_update": "Esta acción va a actualizar {items}.",
        "act_delete": "Esta acción va a eliminar {items}.",
        "act_read": "Esta acción va a consultar {items}, sin modificar nada.",
        "act_other": "Esta acción va a afectar {items}.",
        "operations_header": "Operaciones",
        "affected_items": "Elementos afectados",
        "and_more": "y {count} más…",
        "item_date_connector": "el",  # "test el 6 de febrero de 2026"
    },
    "de": {
        "title": "Bestätigung der Massenoperation",
        "items_suffix": "Elemente",
        "items_suffix_one": "Element",
        "confirm_question": "Möchtest du fortfahren?",
        "act_send": "Diese Aktion wird {items} senden.",
        "act_create": "Diese Aktion wird {items} erstellen.",
        "act_update": "Diese Aktion wird {items} aktualisieren.",
        "act_delete": "Diese Aktion wird {items} löschen.",
        "act_read": "Diese Aktion wird {items} abrufen, ohne etwas zu ändern.",
        "act_other": "Diese Aktion wird {items} betreffen.",
        "operations_header": "Operationen",
        "affected_items": "Betroffene Elemente",
        "and_more": "und {count} weitere …",
        "item_date_connector": "am",  # "test am 6. Februar 2026"
    },
    "it": {
        "title": "Conferma operazione in blocco",
        "items_suffix": "elementi",
        "items_suffix_one": "elemento",
        "confirm_question": "Vuoi continuare?",
        "act_send": "Questa azione invierà {items}.",
        "act_create": "Questa azione creerà {items}.",
        "act_update": "Questa azione aggiornerà {items}.",
        "act_delete": "Questa azione eliminerà {items}.",
        "act_read": "Questa azione consulterà {items}, senza modificare nulla.",
        "act_other": "Questa azione riguarderà {items}.",
        "operations_header": "Operazioni",
        "affected_items": "Elementi interessati",
        "and_more": "e altri {count}…",
        "item_date_connector": "il",  # "test il 6 febbraio 2026"
    },
    "zh-CN": {
        "title": "批量操作确认",
        "items_suffix": "个项目",
        "items_suffix_one": "个项目",
        "confirm_question": "是否继续？",
        "act_send": "此操作将发送 {items}。",
        "act_create": "此操作将创建 {items}。",
        "act_update": "此操作将更新 {items}。",
        "act_delete": "此操作将删除 {items}。",
        "act_read": "此操作将查看 {items}，不会更改任何内容。",
        "act_other": "此操作将影响 {items}。",
        "operations_header": "操作",
        "affected_items": "受影响的项目",
        "and_more": "以及其他 {count} 项……",
        "item_date_connector": "",  # Chinese uses no connector: "test 2026年2月6日"
    },
}

# =============================================================================
# FOR_EACH EDIT - Messages for item exclusion during bulk confirmation
# =============================================================================
# Used when user wants to exclude specific items from the list
# Example: "remove emails from Guy Savoy" → filters out matching items

_FOR_EACH_EDIT_UI: dict[str, dict[str, str]] = {
    "fr": {
        "exclude_action": "Modifier la liste",
        "items_excluded": "**{count}** élément(s) retiré(s) de la liste.",
        "all_items_excluded": "Tous les éléments ont été retirés. Opération annulée.",
        "filtered_list_header": "Liste mise à jour ({count} éléments restants) :",
        "filter_instruction": "Tu peux retirer des éléments en décrivant lesquels exclure.",
        "no_criteria": "Je n'ai pas compris quels éléments retirer. Peux-tu préciser ?",
    },
    "en": {
        "exclude_action": "Modify list",
        "items_excluded": "**{count}** item(s) removed from the list.",
        "all_items_excluded": "All items have been removed. Operation cancelled.",
        "filtered_list_header": "Updated list ({count} items remaining):",
        "filter_instruction": "You can remove items by describing which ones to exclude.",
        "no_criteria": "I didn't understand which items to remove. Can you clarify?",
    },
    "es": {
        "exclude_action": "Modificar lista",
        "items_excluded": "**{count}** elemento(s) eliminado(s) de la lista.",
        "all_items_excluded": "Todos los elementos han sido eliminados. Operación cancelada.",
        "filtered_list_header": "Lista actualizada ({count} elementos restantes):",
        "filter_instruction": "Puedes eliminar elementos describiendo cuáles excluir.",
        "no_criteria": "No entendí qué elementos eliminar. ¿Puedes aclarar?",
    },
    "de": {
        "exclude_action": "Liste ändern",
        "items_excluded": "**{count}** Element(e) aus der Liste entfernt.",
        "all_items_excluded": "Alle Elemente wurden entfernt. Operation abgebrochen.",
        "filtered_list_header": "Aktualisierte Liste ({count} Elemente verbleibend):",
        "filter_instruction": "Du kannst Elemente entfernen, indem du beschreibst, welche ausgeschlossen werden sollen.",
        "no_criteria": "Ich habe nicht verstanden, welche Elemente entfernt werden sollen. Kannst du das präzisieren?",
    },
    "it": {
        "exclude_action": "Modifica lista",
        "items_excluded": "**{count}** elemento/i rimosso/i dalla lista.",
        "all_items_excluded": "Tutti gli elementi sono stati rimossi. Operazione annullata.",
        "filtered_list_header": "Lista aggiornata ({count} elementi rimanenti):",
        "filter_instruction": "Puoi rimuovere elementi descrivendo quali escludere.",
        "no_criteria": "Non ho capito quali elementi rimuovere. Puoi chiarire?",
    },
    "zh-CN": {
        "exclude_action": "修改列表",
        "items_excluded": "已从列表中移除 **{count}** 个项目。",
        "all_items_excluded": "所有项目已被移除。操作已取消。",
        "filtered_list_header": "更新后的列表（剩余 {count} 个项目）：",
        "filter_instruction": "你可以通过描述要排除的项目来移除它们。",
        "no_criteria": "我不明白要移除哪些项目。你能说明吗？",
    },
}

# =============================================================================
# DESTRUCTIVE CONFIRM - UI labels for destructive operations
# =============================================================================

_DESTRUCTIVE_CONFIRM_UI: dict[str, dict[str, str]] = {
    "fr": {
        "title": "Confirmation requise",
        "affected_items": "Éléments concernés",
        "and_more": "et {count} autre(s)…",
        "default_warning": "Cette action est irréversible.",
        "confirm_question": "Confirmes-tu cette suppression ?",
        "unnamed_item": "élément sans nom",
    },
    "en": {
        "title": "Confirmation required",
        "affected_items": "Affected items",
        "and_more": "and {count} more…",
        "default_warning": "This action cannot be undone.",
        "confirm_question": "Do you confirm this deletion?",
        "unnamed_item": "unnamed item",
    },
    "es": {
        "title": "Confirmación requerida",
        "affected_items": "Elementos afectados",
        "and_more": "y {count} más…",
        "default_warning": "Esta acción es irreversible.",
        "confirm_question": "¿Confirmas esta eliminación?",
        "unnamed_item": "elemento sin nombre",
    },
    "de": {
        "title": "Bestätigung erforderlich",
        "affected_items": "Betroffene Elemente",
        "and_more": "und {count} weitere …",
        "default_warning": "Diese Aktion kann nicht rückgängig gemacht werden.",
        "confirm_question": "Bestätigst du diese Löschung?",
        "unnamed_item": "Element ohne Namen",
    },
    "it": {
        "title": "Conferma richiesta",
        "affected_items": "Elementi interessati",
        "and_more": "e altri {count}…",
        "default_warning": "Questa azione è irreversibile.",
        "confirm_question": "Confermi questa eliminazione?",
        "unnamed_item": "elemento senza nome",
    },
    "zh-CN": {
        "title": "需要确认",
        "affected_items": "受影响的项目",
        "and_more": "以及其他 {count} 项……",
        "default_warning": "此操作无法撤销。",
        "confirm_question": "确认删除吗？",
        "unnamed_item": "未命名项目",
    },
}

# Action-specific titles for destructive confirmation.
# Replaces the generic "Confirmation requise" with a clear title describing
# the type of action, so users understand what they are approving.
# Keys are draft_type values containing "_delete" (e.g., "email_delete").
# Fallback: generic title from _DESTRUCTIVE_CONFIRM_UI.
_DESTRUCTIVE_CONFIRM_ACTION_TITLES: dict[str, dict[str, str]] = {
    "fr": {
        "email_delete": "Confirmation de suppression",
        "event_delete": "Confirmation de suppression",
        "contact_delete": "Confirmation de suppression",
        "task_delete": "Confirmation de suppression",
        "file_delete": "Confirmation de suppression",
        "label_delete": "Confirmation de suppression",
        "email_filter_delete": "Confirmation de suppression",
        "reminder_delete": "Confirmation de suppression",
        "ticket_delete": "Confirmation de suppression",
        "email": "Confirmation d'envoi",
        "email_reply": "Confirmation de réponse",
        "event_answer": "Confirmation de réponse",
        "file_share": "Confirmation de partage",
        "email_forward": "Confirmation de transfert",
        "event": "Confirmation de création",
        "event_update": "Confirmation de modification",
        "contact": "Confirmation de création",
        "contact_update": "Confirmation de modification",
        "task": "Confirmation de création",
        "task_update": "Confirmation de modification",
    },
    "en": {
        "email_delete": "Confirm deletion",
        "event_delete": "Confirm deletion",
        "contact_delete": "Confirm deletion",
        "task_delete": "Confirm deletion",
        "file_delete": "Confirm deletion",
        "label_delete": "Confirm deletion",
        "email_filter_delete": "Confirm deletion",
        "reminder_delete": "Confirm deletion",
        "ticket_delete": "Confirm deletion",
        "email": "Confirm sending",
        "email_reply": "Confirm reply",
        "event_answer": "Confirm answer",
        "file_share": "Confirm sharing",
        "email_forward": "Confirm forwarding",
        "event": "Confirm creation",
        "event_update": "Confirm modification",
        "contact": "Confirm creation",
        "contact_update": "Confirm modification",
        "task": "Confirm creation",
        "task_update": "Confirm modification",
    },
    "es": {
        "email_delete": "Confirmar eliminación",
        "event_delete": "Confirmar eliminación",
        "contact_delete": "Confirmar eliminación",
        "task_delete": "Confirmar eliminación",
        "file_delete": "Confirmar eliminación",
        "label_delete": "Confirmar eliminación",
        "email_filter_delete": "Confirmar eliminación",
        "reminder_delete": "Confirmar eliminación",
        "ticket_delete": "Confirmar eliminación",
        "email": "Confirmar envío",
        "email_reply": "Confirmar respuesta",
        "event_answer": "Confirmar respuesta",
        "file_share": "Confirmar uso compartido",
        "email_forward": "Confirmar reenvío",
        "event": "Confirmar creación",
        "event_update": "Confirmar modificación",
        "contact": "Confirmar creación",
        "contact_update": "Confirmar modificación",
        "task": "Confirmar creación",
        "task_update": "Confirmar modificación",
    },
    "de": {
        "email_delete": "Löschung bestätigen",
        "event_delete": "Löschung bestätigen",
        "contact_delete": "Löschung bestätigen",
        "task_delete": "Löschung bestätigen",
        "file_delete": "Löschung bestätigen",
        "label_delete": "Löschung bestätigen",
        "email_filter_delete": "Löschung bestätigen",
        "reminder_delete": "Löschung bestätigen",
        "ticket_delete": "Löschung bestätigen",
        "email": "Versand bestätigen",
        "email_reply": "Antwort bestätigen",
        "event_answer": "Antwort bestätigen",
        "file_share": "Freigabe bestätigen",
        "email_forward": "Weiterleitung bestätigen",
        "event": "Erstellung bestätigen",
        "event_update": "Änderung bestätigen",
        "contact": "Erstellung bestätigen",
        "contact_update": "Änderung bestätigen",
        "task": "Erstellung bestätigen",
        "task_update": "Änderung bestätigen",
    },
    "it": {
        "email_delete": "Conferma eliminazione",
        "event_delete": "Conferma eliminazione",
        "contact_delete": "Conferma eliminazione",
        "task_delete": "Conferma eliminazione",
        "file_delete": "Conferma eliminazione",
        "label_delete": "Conferma eliminazione",
        "email_filter_delete": "Conferma eliminazione",
        "reminder_delete": "Conferma eliminazione",
        "ticket_delete": "Conferma eliminazione",
        "email": "Conferma invio",
        "email_reply": "Conferma risposta",
        "event_answer": "Conferma risposta",
        "file_share": "Conferma condivisione",
        "email_forward": "Conferma inoltro",
        "event": "Conferma creazione",
        "event_update": "Conferma modifica",
        "contact": "Conferma creazione",
        "contact_update": "Conferma modifica",
        "task": "Conferma creazione",
        "task_update": "Conferma modifica",
    },
    "zh-CN": {
        "email_delete": "确认删除",
        "event_delete": "确认删除",
        "contact_delete": "确认删除",
        "task_delete": "确认删除",
        "file_delete": "确认删除",
        "label_delete": "确认删除",
        "email_filter_delete": "确认删除",
        "reminder_delete": "确认删除",
        "ticket_delete": "确认删除",
        "email": "确认发送",
        "email_reply": "确认回复",
        "event_answer": "确认回复",
        "file_share": "确认共享",
        "email_forward": "确认转发",
        "event": "确认创建",
        "event_update": "确认修改",
        "contact": "确认创建",
        "contact_update": "确认修改",
        "task": "确认创建",
        "task_update": "确认修改",
    },
}

# Operation descriptions for destructive confirm
_DESTRUCTIVE_OPERATION_DESCRIPTIONS: dict[str, dict[str, str]] = {
    "fr": {
        "delete_emails": "Tu es sur le point de supprimer **{count} email(s)**.",
        "delete_contacts": "Tu es sur le point de supprimer **{count} contact(s)**.",
        "delete_events": "Tu es sur le point de supprimer **{count} événement(s)**.",
        "delete_tasks": "Tu es sur le point de supprimer **{count} tâche(s)**.",
        "delete_files": "Tu es sur le point de supprimer **{count} fichier(s)**.",
        "delete_labels": "Tu es sur le point de supprimer **{count} label(s)**.",
        "unknown": "Tu es sur le point d'effectuer une opération sur **{count} élément(s)**.",
    },
    "en": {
        "delete_emails": "You are about to delete **{count} email(s)**.",
        "delete_contacts": "You are about to delete **{count} contact(s)**.",
        "delete_events": "You are about to delete **{count} event(s)**.",
        "delete_tasks": "You are about to delete **{count} task(s)**.",
        "delete_files": "You are about to delete **{count} file(s)**.",
        "delete_labels": "You are about to delete **{count} label(s)**.",
        "unknown": "You are about to perform an operation on **{count} item(s)**.",
    },
    "es": {
        "delete_emails": "Estás a punto de eliminar **{count} email(s)**.",
        "delete_contacts": "Estás a punto de eliminar **{count} contacto(s)**.",
        "delete_events": "Estás a punto de eliminar **{count} evento(s)**.",
        "delete_tasks": "Estás a punto de eliminar **{count} tarea(s)**.",
        "delete_files": "Estás a punto de eliminar **{count} archivo(s)**.",
        "delete_labels": "Estás a punto de eliminar **{count} etiqueta(s)**.",
        "unknown": "Estás a punto de realizar una operación en **{count} elemento(s)**.",
    },
    "de": {
        "delete_emails": "Du bist dabei, **{count} E-Mail(s)** zu löschen.",
        "delete_contacts": "Du bist dabei, **{count} Kontakt(e)** zu löschen.",
        "delete_events": "Du bist dabei, **{count} Termin(e)** zu löschen.",
        "delete_tasks": "Du bist dabei, **{count} Aufgabe(n)** zu löschen.",
        "delete_files": "Du bist dabei, **{count} Datei(en)** zu löschen.",
        "delete_labels": "Du bist dabei, **{count} Label(s)** zu löschen.",
        "unknown": "Du bist dabei, eine Operation an **{count} Element(en)** durchzuführen.",
    },
    "it": {
        "delete_emails": "Stai per eliminare **{count} email**.",
        "delete_contacts": "Stai per eliminare **{count} contatto/i**.",
        "delete_events": "Stai per eliminare **{count} evento/i**.",
        "delete_tasks": "Stai per eliminare **{count} attività**.",
        "delete_files": "Stai per eliminare **{count} file**.",
        "delete_labels": "Stai per eliminare **{count} etichetta/e**.",
        "unknown": "Stai per eseguire un'operazione su **{count} elemento/i**.",
    },
    "zh-CN": {
        "delete_emails": "你即将删除 **{count} 封邮件**。",
        "delete_contacts": "你即将删除 **{count} 个联系人**。",
        "delete_events": "你即将删除 **{count} 个日程**。",
        "delete_tasks": "你即将删除 **{count} 个任务**。",
        "delete_files": "你即将删除 **{count} 个文件**。",
        "delete_labels": "你即将删除 **{count} 个标签**。",
        "unknown": "你即将对 **{count} 个项目** 执行操作。",
    },
}

# =============================================================================
# INSUFFICIENT CONTENT - Clarification questions when content is missing
# =============================================================================

# Questions per domain when content is insufficient
_INSUFFICIENT_CONTENT_QUESTIONS: dict[str, dict[str, str]] = {
    "email": {
        "fr": "Que souhaites-tu écrire dans cet email ?",
        "en": "What would you like to write in this email?",
        "es": "¿Qué quieres escribir en este email?",
        "de": "Was möchtest du in diese E-Mail schreiben?",
        "it": "Cosa vuoi scrivere in questa email?",
        "zh-CN": "你想在这封邮件中写什么？",
    },
    "email_subject": {
        "fr": "Quel est le sujet de cet email ?",
        "en": "What is the subject of this email?",
        "es": "¿Cuál es el asunto de este email?",
        "de": "Was ist der Betreff dieser E-Mail?",
        "it": "Qual è l'oggetto di questa email?",
        "zh-CN": "这封邮件的主题是什么？",
    },
    "event": {
        "fr": "De quoi s'agit-il pour cet événement ? (titre, description…)",
        "en": "What is this event about? (title, description…)",
        "es": "¿De qué trata este evento? (título, descripción…)",
        "de": "Worum geht es bei diesem Termin? (Titel, Beschreibung …)",
        "it": "Di cosa tratta questo evento? (titolo, descrizione…)",
        "zh-CN": "这个活动是关于什么的？（标题、描述……）",
    },
    "task": {
        "fr": "Quelle est cette tâche ? (titre, description…)",
        "en": "What is this task about? (title, description…)",
        "es": "¿De qué trata esta tarea? (título, descripción…)",
        "de": "Was ist diese Aufgabe? (Titel, Beschreibung …)",
        "it": "Di cosa tratta questa attività? (titolo, descrizione…)",
        "zh-CN": "这个任务是关于什么的？（标题、描述……）",
    },
    "contact": {
        "fr": "Quelles informations veux-tu ajouter pour ce contact ?",
        "en": "What information would you like to add for this contact?",
        "es": "¿Qué información quieres añadir para este contacto?",
        "de": "Welche Informationen möchtest du für diesen Kontakt hinzufügen?",
        "it": "Quali informazioni vuoi aggiungere per questo contatto?",
        "zh-CN": "你想为这个联系人添加什么信息？",
    },
    "email_reply": {
        "fr": "Que souhaites-tu répondre ?",
        "en": "What would you like to reply?",
        "es": "¿Qué quieres responder?",
        "de": "Was möchtest du antworten?",
        "it": "Cosa vuoi rispondere?",
        "zh-CN": "你想回复什么？",
    },
    "email_forward": {
        "fr": "À qui souhaites-tu transférer cet email ?",
        "en": "Who would you like to forward this email to?",
        "es": "¿A quién quieres reenviar este email?",
        "de": "An wen möchtest du diese E-Mail weiterleiten?",
        "it": "A chi vuoi inoltrare questa email?",
        "zh-CN": "你想将这封邮件转发给谁？",
    },
}

# Generic fallback for unknown domains
_INSUFFICIENT_CONTENT_GENERIC: dict[str, str] = {
    "fr": "Peux-tu me donner plus de détails sur ce que tu souhaites faire ?",
    "en": "Can you give me more details about what you want to do?",
    "es": "¿Puedes darme más detalles sobre lo que quieres hacer?",
    "de": "Kannst du mir mehr Details geben, was du tun möchtest?",
    "it": "Puoi darmi più dettagli su cosa vuoi fare?",
    "zh-CN": "你能告诉我更多关于你想做什么的细节吗？",
}

# =============================================================================
# SEMANTIC ISSUE → CLARIFICATION QUESTION
# =============================================================================
# Asked when a MUTATION plan exhausted its auto-replans and the user has to
# unblock the turn (semantic_validator_node's safety net).
#
# These exist because the node used to recycle the ISSUE DESCRIPTION as the
# question — English technical literals whose own docstring says they are "for
# the trace and the replan prompt". Production 2026-08-02 delivered
# "for_each pattern issue detected" to a French account.
#
# Written for someone who has never read the code: no identifier, no internal
# vocabulary, and always an actual question — the user is being asked to
# unblock the turn, the sentence must make that obvious. Informal "tu" in
# French, like the rest of this module.
# Guarded by tests/unit/core/test_i18n_semantic_clarification.py (completeness,
# six languages, no jargon) and by an ADR-085 boot assert.

_SEMANTIC_ISSUE_QUESTIONS: dict[str, dict[str, str]] = {
    # --- Scope: how many items, and which ones ---------------------------
    "cardinality_mismatch": {
        "fr": "Veux-tu que je le fasse pour tous les éléments concernés, ou pour un seul ?",
        "en": "Should I do this for every matching item, or just one?",
        "es": "¿Lo hago para todos los elementos, o solo para uno?",
        "de": "Soll ich das für alle betroffenen Einträge tun oder nur für einen?",
        "it": "Lo faccio per tutti gli elementi, o solo per uno?",
        "zh-CN": "需要我对所有相关项目执行，还是只对其中一个？",
    },
    "for_each_missing_cardinality": {
        "fr": "Veux-tu que je le fasse pour tous les éléments concernés, ou pour un seul ?",
        "en": "Should I do this for every matching item, or just one?",
        "es": "¿Lo hago para todos los elementos, o solo para uno?",
        "de": "Soll ich das für alle betroffenen Einträge tun oder nur für einen?",
        "it": "Lo faccio per tutti gli elementi, o solo per uno?",
        "zh-CN": "需要我对所有相关项目执行，还是只对其中一个？",
    },
    "for_each_max_exceeded": {
        "fr": "Cela concerne beaucoup d'éléments. Sur combien veux-tu que j'agisse ?",
        "en": "That covers a lot of items. How many should I act on?",
        "es": "Esto afecta a muchos elementos. ¿Sobre cuántos quieres que actúe?",
        "de": "Das betrifft viele Einträge. Bei wie vielen soll ich handeln?",
        "it": "Riguarda molti elementi. Su quanti vuoi che agisca?",
        "zh-CN": "这涉及很多项目。你希望我处理多少个？",
    },
    "scope_overflow": {
        "fr": "Je risque d'en faire plus que ce que tu demandes. Peux-tu préciser ce que je dois traiter ?",
        "en": "I might do more than you asked. Can you tell me exactly what to cover?",
        "es": "Podría hacer más de lo que pides. ¿Puedes precisar qué debo tratar?",
        "de": "Ich würde mehr tun als gewünscht. Kannst du genauer sagen, was ich abdecken soll?",
        "it": "Rischio di fare più di quanto chiedi. Puoi precisare cosa devo trattare?",
        "zh-CN": "我可能会超出你的要求。能否明确我需要处理的范围？",
    },
    "scope_underflow": {
        "fr": "Je risque d'en oublier une partie. Peux-tu préciser tout ce que je dois traiter ?",
        "en": "I might leave part of it out. Can you tell me everything I should cover?",
        "es": "Podría dejarme una parte. ¿Puedes precisar todo lo que debo tratar?",
        "de": "Ich könnte einen Teil auslassen. Kannst du sagen, was alles dazugehört?",
        "it": "Rischio di tralasciare una parte. Puoi precisare tutto ciò che devo trattare?",
        "zh-CN": "我可能会遗漏一部分。能否说明我需要处理的全部内容？",
    },
    # --- Missing or wrong information ------------------------------------
    "insufficient_content": {
        "fr": "Il me manque des informations pour agir. Peux-tu m'en dire un peu plus ?",
        "en": "I am missing some information to act. Can you tell me a bit more?",
        "es": "Me falta información para actuar. ¿Puedes contarme un poco más?",
        "de": "Mir fehlen Informationen zum Handeln. Kannst du mir mehr sagen?",
        "it": "Mi mancano informazioni per agire. Puoi dirmi qualcosa in più?",
        "zh-CN": "我还缺少一些信息才能执行。你能再补充一点吗？",
    },
    "wrong_parameters": {
        "fr": "Certaines informations ne me semblent pas justes. Peux-tu me les confirmer ?",
        "en": "Some of the details do not look right. Can you confirm them?",
        "es": "Algunos datos no me parecen correctos. ¿Puedes confirmármelos?",
        "de": "Einige Angaben wirken nicht stimmig. Kannst du sie bestätigen?",
        "it": "Alcune informazioni non mi sembrano corrette. Puoi confermarmele?",
        "zh-CN": "有些信息看起来不太对。你能确认一下吗？",
    },
    "missing_step": {
        "fr": "Il me manque une étape pour aller au bout. Peux-tu me préciser ce que tu attends ?",
        "en": "I am missing a step to see this through. Can you tell me what you expect?",
        "es": "Me falta un paso para completarlo. ¿Puedes precisar qué esperas?",
        "de": "Mir fehlt ein Schritt bis zum Ende. Kannst du sagen, was du erwartest?",
        "it": "Mi manca un passaggio per arrivare in fondo. Puoi precisare cosa ti aspetti?",
        "zh-CN": "我还缺少一个步骤才能完成。你能说明期望的结果吗？",
    },
    # --- Ambiguity: acting now would be a guess ---------------------------
    "dangerous_ambiguity": {
        "fr": "Ta demande peut se comprendre de plusieurs façons, et l'action est irréversible. Peux-tu confirmer ce que je dois faire ?",
        "en": "Your request can be read several ways and the action cannot be undone. Can you confirm what I should do?",
        "es": "Tu petición puede entenderse de varias formas y la acción es irreversible. ¿Puedes confirmar qué debo hacer?",
        "de": "Deine Anfrage lässt mehrere Deutungen zu und die Aktion ist endgültig. Kannst du bestätigen, was ich tun soll?",
        "it": "La tua richiesta si può intendere in più modi e l'azione è irreversibile. Puoi confermare cosa devo fare?",
        "zh-CN": "你的请求有多种理解方式，而该操作无法撤销。能否确认我应该怎么做？",
    },
    "implicit_assumption": {
        "fr": "Je devrais deviner une information que tu n'as pas donnée. Peux-tu me la préciser ?",
        "en": "I would have to guess something you have not told me. Can you fill it in?",
        "es": "Tendría que adivinar un dato que no me has dado. ¿Puedes precisármelo?",
        "de": "Ich müsste etwas erraten, das du nicht gesagt hast. Kannst du es ergänzen?",
        "it": "Dovrei indovinare un dato che non mi hai dato. Puoi precisarmelo?",
        "zh-CN": "我需要猜测你未提供的信息。能否补充说明？",
    },
    # --- The assistant cannot do it as asked ------------------------------
    "hallucinated_capability": {
        "fr": "Je ne sais pas faire cela tel quel. Peux-tu me dire autrement ce que tu veux obtenir ?",
        "en": "I cannot do that as asked. Can you tell me differently what you want to achieve?",
        "es": "No sé hacer eso tal cual. ¿Puedes decirme de otra forma qué quieres conseguir?",
        "de": "So kann ich das nicht tun. Kannst du anders beschreiben, was du erreichen willst?",
        "it": "Non so farlo così com'è. Puoi dirmi in altro modo cosa vuoi ottenere?",
        "zh-CN": "我无法按原样完成。你能换个方式说明想达成什么吗？",
    },
    # --- The plan does not hold together ----------------------------------
    "ghost_dependency": {
        "fr": "Je n'arrive pas à enchaîner les étapes de ta demande. Peux-tu me la décrire en une phrase simple ?",
        "en": "I cannot chain the steps of your request. Can you describe it in one simple sentence?",
        "es": "No consigo encadenar los pasos de tu petición. ¿Puedes describirla en una frase sencilla?",
        "de": "Ich bekomme die Schritte nicht verkettet. Kannst du es in einem einfachen Satz beschreiben?",
        "it": "Non riesco a concatenare i passaggi. Puoi descrivermelo in una frase semplice?",
        "zh-CN": "我无法把各个步骤串联起来。能否用一句话简单描述？",
    },
    "logical_cycle": {
        "fr": "Les étapes de ta demande tournent en rond. Peux-tu me dire par quoi commencer ?",
        "en": "The steps of your request loop back on themselves. Can you tell me where to start?",
        "es": "Los pasos de tu petición dan vueltas. ¿Puedes decirme por dónde empezar?",
        "de": "Die Schritte drehen sich im Kreis. Kannst du sagen, womit ich anfangen soll?",
        "it": "I passaggi girano in tondo. Puoi dirmi da dove cominciare?",
        "zh-CN": "这些步骤形成了循环。能否告诉我应该从哪里开始？",
    },
    "for_each_invalid_reference": {
        "fr": "Je n'arrive pas à relier cette action aux éléments concernés. Peux-tu me dire sur quoi l'appliquer ?",
        "en": "I cannot tie this action to the items involved. Can you tell me what to apply it to?",
        "es": "No consigo vincular esta acción con los elementos. ¿Puedes decirme sobre qué aplicarla?",
        "de": "Ich kann die Aktion den Einträgen nicht zuordnen. Worauf soll ich sie anwenden?",
        "it": "Non riesco a collegare l'azione agli elementi. Puoi dirmi su cosa applicarla?",
        "zh-CN": "我无法把该操作与相关项目对应起来。能否说明应用到哪些内容？",
    },
    "for_each_missing_item_ref": {
        "fr": "Je ne sais pas à quels éléments appliquer cette action. Peux-tu me les indiquer ?",
        "en": "I do not know which items to apply this to. Can you point them out?",
        "es": "No sé a qué elementos aplicar esto. ¿Puedes indicármelos?",
        "de": "Ich weiß nicht, auf welche Einträge ich das anwenden soll. Kannst du sie nennen?",
        "it": "Non so a quali elementi applicarlo. Puoi indicarmeli?",
        "zh-CN": "我不知道该对哪些项目执行。能否指明？",
    },
}

#: The hard validator's oversize verdict, phrased for the user with the exact
#: numbers. NOT part of ``_SEMANTIC_ISSUE_QUESTIONS``: that table is keyed by
#: ``SemanticIssueType`` and its boot assert rejects any other key. This one
#: is reached from the exhausted-mutation clarification when the PLAN
#: validator recorded a length > max violation — a bound the replanner cannot
#: repair, because the oversize content is the user's own text (prod
#: 2026-08-17, request ba90ff68: three rejections for 6,149 > 2,000 chars and
#: the user was never told the reason). ``{length}`` / ``{max}`` are exact
#: claims — never approximate them.
_CONTENT_TOO_LONG_QUESTION: dict[str, str] = {
    "fr": (
        "Le contenu fait {length} caractères, mais la limite est de {max}. "
        "Peux-tu le raccourcir, ou veux-tu que je le résume ?"
    ),
    "en": (
        "The content is {length} characters long, but the limit is {max}. "
        "Can you shorten it, or should I summarize it?"
    ),
    "es": (
        "El contenido tiene {length} caracteres, pero el límite es {max}. "
        "¿Puedes acortarlo, o quieres que lo resuma?"
    ),
    "de": (
        "Der Inhalt umfasst {length} Zeichen, die Grenze liegt aber bei {max}. "
        "Kannst du ihn kürzen, oder soll ich ihn zusammenfassen?"
    ),
    "it": (
        "Il contenuto è di {length} caratteri, ma il limite è {max}. "
        "Puoi accorciarlo, o vuoi che lo riassuma?"
    ),
    "zh-CN": "内容共 {length} 个字符，但上限为 {max}。你可以缩短它，或者由我来为你总结，好吗？",
}


# =============================================================================
# INSUFFICIENT CONTENT FIELD-SPECIFIC QUESTIONS
# =============================================================================
# Questions for each specific field, used in multi-turn clarification flow.
# Format: "{domain}.{field}": {language: question}
# Fields are asked in priority order defined in constants.INSUFFICIENT_CONTENT_REQUIRED_FIELDS

_INSUFFICIENT_CONTENT_FIELD_QUESTIONS: dict[str, dict[str, str]] = {
    # Email fields (priority: recipient > subject > body)
    "email.recipient": {
        "fr": "À qui veux-tu envoyer cet email ?",
        "en": "Who do you want to send this email to?",
        "es": "¿A quién quieres enviar este email?",
        "de": "An wen möchtest du diese E-Mail senden?",
        "it": "A chi vuoi inviare questa email?",
        "zh-CN": "你想把这封邮件发给谁？",
    },
    "email.subject": {
        "fr": "Quel est le sujet de cet email ?",
        "en": "What is the subject of this email?",
        "es": "¿Cuál es el asunto de este email?",
        "de": "Was ist der Betreff dieser E-Mail?",
        "it": "Qual è l'oggetto di questa email?",
        "zh-CN": "这封邮件的主题是什么？",
    },
    "email.body": {
        "fr": "Que souhaites-tu écrire dans cet email ?",
        "en": "What would you like to write in this email?",
        "es": "¿Qué quieres escribir en este email?",
        "de": "Was möchtest du in diese E-Mail schreiben?",
        "it": "Cosa vuoi scrivere in questa email?",
        "zh-CN": "你想在这封邮件中写什么？",
    },
    # Email reply fields (only body needed — recipient and subject are implicit)
    "email_reply.body": {
        "fr": "Que souhaites-tu répondre ?",
        "en": "What would you like to reply?",
        "es": "¿Qué quieres responder?",
        "de": "Was möchtest du antworten?",
        "it": "Cosa vuoi rispondere?",
        "zh-CN": "你想回复什么？",
    },
    # Email forward fields (recipient required, body optional)
    "email_forward.recipient": {
        "fr": "À qui souhaites-tu transférer cet email ?",
        "en": "Who would you like to forward this email to?",
        "es": "¿A quién quieres reenviar este email?",
        "de": "An wen möchtest du diese E-Mail weiterleiten?",
        "it": "A chi vuoi inoltrare questa email?",
        "zh-CN": "你想将这封邮件转发给谁？",
    },
    # Event fields (priority: title > start_datetime > end_or_duration)
    "event.title": {
        "fr": "Quel est le titre de cet événement ?",
        "en": "What is the title of this event?",
        "es": "¿Cuál es el título de este evento?",
        "de": "Was ist der Titel dieses Termins?",
        "it": "Qual è il titolo di questo evento?",
        "zh-CN": "这个活动的标题是什么？",
    },
    "event.start_datetime": {
        "fr": "Quand commence cet événement ?",
        "en": "When does this event start?",
        "es": "¿Cuándo empieza este evento?",
        "de": "Wann beginnt dieser Termin?",
        "it": "Quando inizia questo evento?",
        "zh-CN": "这个活动什么时候开始？",
    },
    "event.end_or_duration": {
        "fr": "Quelle est la durée ou l'heure de fin ?",
        "en": "What is the duration or end time?",
        "es": "¿Cuál es la duración o la hora de fin?",
        "de": "Wie lange dauert es oder wann endet es?",
        "it": "Qual è la durata o l'ora di fine?",
        "zh-CN": "持续多长时间或结束时间是什么？",
    },
    # Task fields (priority: title > priority > due_date)
    "task.title": {
        "fr": "Quel est le titre de cette tâche ?",
        "en": "What is the title of this task?",
        "es": "¿Cuál es el título de esta tarea?",
        "de": "Was ist der Titel dieser Aufgabe?",
        "it": "Qual è il titolo di questa attività?",
        "zh-CN": "这个任务的标题是什么？",
    },
    "task.priority": {
        "fr": "Quelle est la priorité de cette tâche ?",
        "en": "What is the priority of this task?",
        "es": "¿Cuál es la prioridad de esta tarea?",
        "de": "Welche Priorität hat diese Aufgabe?",
        "it": "Qual è la priorità di questa attività?",
        "zh-CN": "这个任务的优先级是什么？",
    },
    "task.due_date": {
        "fr": "Pour quand est cette tâche ?",
        "en": "When is this task due?",
        "es": "¿Para cuándo es esta tarea?",
        "de": "Bis wann ist diese Aufgabe fällig?",
        "it": "Per quando è questa attività?",
        "zh-CN": "这个任务的截止日期是什么时候？",
    },
    # Contact fields (priority: name > email > phone)
    "contact.name": {
        "fr": "Quel est le nom complet de ce contact ?",
        "en": "What is the full name of this contact?",
        "es": "¿Cuál es el nombre completo de este contacto?",
        "de": "Wie ist der vollständige Name dieses Kontakts?",
        "it": "Qual è il nome completo di questo contatto?",
        "zh-CN": "这个联系人的全名是什么？",
    },
    "contact.email": {
        "fr": "Quelle est l'adresse email de ce contact ?",
        "en": "What is the email address of this contact?",
        "es": "¿Cuál es el email de este contacto?",
        "de": "Wie ist die E-Mail-Adresse dieses Kontakts?",
        "it": "Qual è l'email di questo contatto?",
        "zh-CN": "这个联系人的电子邮件地址是什么？",
    },
    "contact.phone": {
        "fr": "Quel est le numéro de téléphone de ce contact ?",
        "en": "What is the phone number of this contact?",
        "es": "¿Cuál es el teléfono de este contacto?",
        "de": "Wie ist die Telefonnummer dieses Kontakts?",
        "it": "Qual è il numero di telefono di questo contatto?",
        "zh-CN": "这个联系人的电话号码是什么？",
    },
}

# =============================================================================
# ENUMERATED FIELD OPTIONS WITH I18N LABELS
# =============================================================================
# For fields with predefined options (like priority), provide translated labels.
# Format: "{domain}.{field}": {option_value: {language: label}}

_FIELD_OPTION_LABELS: dict[str, dict[str, dict[str, str]]] = {
    "task.priority": {
        "high": {
            "fr": "Haute",
            "en": "High",
            "es": "Alta",
            "de": "Hoch",
            "it": "Alta",
            "zh-CN": "高",
        },
        "medium": {
            "fr": "Moyenne",
            "en": "Medium",
            "es": "Media",
            "de": "Mittel",
            "it": "Media",
            "zh-CN": "中",
        },
        "low": {
            "fr": "Basse",
            "en": "Low",
            "es": "Baja",
            "de": "Niedrig",
            "it": "Bassa",
            "zh-CN": "低",
        },
    },
}

#: How a clarification question offers its choices: the list separator and
#: the brackets around the list, per language (Chinese: « 、 » and full-width
#: brackets, after the question's own full-width « ？ »).
_FIELD_OPTIONS_LIST: dict[str, tuple[str, str]] = {
    "fr": (", ", " ({options})"),
    "en": (", ", " ({options})"),
    "es": (", ", " ({options})"),
    "de": (", ", " ({options})"),
    "it": (", ", " ({options})"),
    "zh-CN": ("、", "（{options}）"),
}

# =============================================================================
# INSUFFICIENT CONTENT DETECTION PATTERNS (per language)
# =============================================================================
# Patterns that indicate a mutation request WITHOUT content.
# Used to detect if user needs clarification before planning.
# These are "trigger patterns" - if query matches and has little remaining text,
# we ask for clarification.
#
# Format: {domain: [list of trigger patterns per language]}
# The detector removes these patterns and checks remaining content length.

_INSUFFICIENT_CONTENT_PATTERNS: dict[str, list[str]] = {
    # Email send patterns - detect "send email to X" without content
    "email": [
        # French
        "envoie un email à",
        "envoie un mail à",
        "envoie email à",
        "envoie mail à",
        "envoyer un email à",
        "envoyer un mail à",
        "email à",
        "mail à",
        "écris un email à",
        "écris un mail à",
        # English
        "send an email to",
        "send email to",
        "send a mail to",
        "send mail to",
        "write an email to",
        "write email to",
        "email to",
        "mail to",
        # Spanish
        "envía un email a",
        "envía un correo a",
        "enviar un email a",
        "enviar un correo a",
        "escribe un email a",
        "escribe un correo a",
        # German
        "schicke eine email an",
        "schicke eine e-mail an",
        "sende eine email an",
        "sende eine e-mail an",
        "email an",
        "e-mail an",
        "schreibe eine email an",
        # Italian
        "invia una email a",
        "invia un'email a",
        "invia una mail a",
        "manda una email a",
        "manda una mail a",
        "scrivi una email a",
        # Chinese
        "发邮件给",
        "发送邮件给",
        "给发邮件",
        "写邮件给",
    ],
    # Email reply patterns (English - post Semantic Pivot)
    # Content = everything after the trigger pattern (e.g., 'reply "merci" to...' → "merci" is body)
    "email_reply": [
        "reply",
        "respond to",
    ],
    # Email forward patterns (English - post Semantic Pivot)
    "email_forward": [
        "forward to",
        "forward email to",
        "forward the email to",
    ],
    # Event creation patterns - detect "create event with X" without details
    "event": [
        # French
        "crée un événement avec",
        "crée un rdv avec",
        "créer un événement avec",
        "créer un rdv avec",
        "planifie un rdv avec",
        "programme un rdv avec",
        "ajoute un événement avec",
        # English
        "create an event with",
        "create event with",
        "schedule a meeting with",
        "schedule meeting with",
        "plan a meeting with",
        "add an event with",
        # Spanish
        "crea un evento con",
        "crear un evento con",
        "programa una reunión con",
        "planifica una cita con",
        # German
        "erstelle einen termin mit",
        "erstelle ein ereignis mit",
        "plane ein treffen mit",
        "termin mit",
        # Italian
        "crea un evento con",
        "creare un evento con",
        "pianifica un incontro con",
        "programma un appuntamento con",
        # Chinese
        "创建活动与",
        "安排会议与",
        "预约与",
    ],
    # Task creation patterns
    "task": [
        # French
        "crée une tâche",
        "créer une tâche",
        "ajoute une tâche",
        "nouvelle tâche",
        # English
        "create a task",
        "create task",
        "add a task",
        "new task",
        # Spanish
        "crea una tarea",
        "crear una tarea",
        "añade una tarea",
        "nueva tarea",
        # German
        "erstelle eine aufgabe",
        "neue aufgabe",
        "aufgabe hinzufügen",
        # Italian
        "crea un'attività",
        "creare un'attività",
        "aggiungi un'attività",
        "nuova attività",
        # Chinese
        "创建任务",
        "新建任务",
        "添加任务",
    ],
    # Contact creation patterns
    "contact": [
        # French
        "crée un contact",
        "créer un contact",
        "ajoute un contact",
        "nouveau contact",
        # English
        "create a contact",
        "create contact",
        "add a contact",
        "new contact",
        # Spanish
        "crea un contacto",
        "crear un contacto",
        "añade un contacto",
        "nuevo contacto",
        # German
        "erstelle einen kontakt",
        "neuer kontakt",
        "kontakt hinzufügen",
        # Italian
        "crea un contatto",
        "creare un contatto",
        "aggiungi un contatto",
        "nuovo contatto",
        # Chinese
        "创建联系人",
        "新建联系人",
        "添加联系人",
    ],
}

# =============================================================================
# EARLY RECIPIENT DETECTION - Pre-planner recipient presence check
# =============================================================================
# Patterns to detect if a recipient is mentioned in the (English) request.
# Used by detect_early_insufficient_content() after Semantic Pivot (English).
#
# Note: These patterns check the ENGLISH version of the request since
# the Semantic Pivot translates to English before this detection runs.
# =============================================================================

EARLY_RECIPIENT_PATTERNS: list[str] = [" to ", " for "]

# =============================================================================
# DRAFT TYPE EMOJIS
# =============================================================================
# Note: per-DraftType emojis now live in DRAFT_DISPLAY_REGISTRY (see ADR-085).
# This file no longer holds a dedicated DRAFT_TYPE_EMOJIS map — the canonical
# accessor is HitlMessages.get_draft_emoji() further below, which delegates to
# the registry.

# =============================================================================
# HITL RESUMPTION — reformulated user intents (EDIT) and refusal (REJECT)
# =============================================================================
# When a user EDITs a HITL draft/plan, the original user message is replaced by
# a reformulated intent that matches the modified parameters (so the response
# node does not see a stale message). These reformulations impersonate the
# user's voice and are visible in the conversation, so they MUST be localized —
# a hardcoded French phrase leaks into a non-FR user's transcript.
#
# Placeholders resolved via ``str.format``: ``{value}``, ``{tool}``.


class ReformulationKind(StrEnum):
    """The kinds of HITL EDIT reformulation (keys of _REFORMULATION_TEMPLATES).

    Using an enum instead of bare strings makes a typo a type error at the call
    site and lets a test assert the templates table is exhaustive — so
    ``get_reformulation`` can never silently return an empty message.
    """

    SEARCH_QUERY = "search_query"
    SEARCH_EMAILS = "search_emails"
    SEND_TO = "send_to"
    SEARCH_EVENTS = "search_events"
    EXECUTE_PARAMS = "execute_params"
    EXECUTE_MODIFIED = "execute_modified"
    EXECUTE_TOOL_MODIFIED = "execute_tool_modified"


_REFORMULATION_TEMPLATES: dict[ReformulationKind, dict[str, str]] = {
    ReformulationKind.SEARCH_QUERY: {
        "fr": "recherche {value}",
        "en": "search {value}",
        "es": "busca {value}",
        "de": "suche {value}",
        "it": "cerca {value}",
        "zh-CN": "搜索 {value}",
    },
    ReformulationKind.SEARCH_EMAILS: {
        "fr": "recherche emails {value}",
        "en": "search emails {value}",
        "es": "busca correos {value}",
        "de": "suche E-Mails {value}",
        "it": "cerca email {value}",
        "zh-CN": "搜索邮件 {value}",
    },
    ReformulationKind.SEND_TO: {
        "fr": "envoie à {value}",
        "en": "send to {value}",
        "es": "envía a {value}",
        "de": "sende an {value}",
        "it": "invia a {value}",
        "zh-CN": "发送给 {value}",
    },
    ReformulationKind.SEARCH_EVENTS: {
        "fr": "recherche événements {value}",
        "en": "search events {value}",
        "es": "busca eventos {value}",
        "de": "suche Termine {value}",
        "it": "cerca eventi {value}",
        "zh-CN": "搜索日程 {value}",
    },
    ReformulationKind.EXECUTE_PARAMS: {
        "fr": "exécute avec: {value}",
        "en": "execute with: {value}",
        "es": "ejecuta con: {value}",
        "de": "führe aus mit: {value}",
        "it": "esegui con: {value}",
        "zh-CN": "执行，参数为：{value}",
    },
    ReformulationKind.EXECUTE_MODIFIED: {
        "fr": "exécute avec les paramètres modifiés",
        "en": "execute with the modified parameters",
        "es": "ejecuta con los parámetros modificados",
        "de": "führe mit den geänderten Parametern aus",
        "it": "esegui con i parametri modificati",
        "zh-CN": "使用修改后的参数执行",
    },
    ReformulationKind.EXECUTE_TOOL_MODIFIED: {
        "fr": "exécute {tool} avec les paramètres modifiés",
        "en": "execute {tool} with the modified parameters",
        "es": "ejecuta {tool} con los parámetros modificados",
        "de": "führe {tool} mit den geänderten Parametern aus",
        "it": "esegui {tool} con i parametri modificati",
        "zh-CN": "使用修改后的参数执行 {tool}",
    },
}

# Enriched HumanMessage injected on a tool-level REJECT: steers the response
# node to treat the refusal as a user choice (not a technical error). Injected
# into the conversation, so localized. Placeholder: ``{user_response}``.
_REJECT_ENRICHED_MESSAGE: dict[str, str] = {
    "fr": (
        "[REFUS UTILISATEUR]\n"
        "L'utilisateur a explicitement refusé l'action proposée en disant : '{user_response}'\n\n"
        "IMPORTANT: Ceci est un REFUS UTILISATEUR, PAS une erreur technique.\n"
        "Réponse attendue:\n"
        "- Accuse réception de manière concise (ex: 'Pas de problème')\n"
        "- Demande ce qu'il souhaite faire à la place\n"
        "- NE mentionne AUCUN problème technique, erreur système, ou indisponibilité de service"
    ),
    "en": (
        "[USER REFUSAL]\n"
        "The user explicitly refused the proposed action by saying: '{user_response}'\n\n"
        "IMPORTANT: This is a USER REFUSAL, NOT a technical error.\n"
        "Expected response:\n"
        "- Acknowledge concisely (e.g. 'No problem')\n"
        "- Ask what they would like to do instead\n"
        "- Do NOT mention any technical problem, system error, or service unavailability"
    ),
    "es": (
        "[RECHAZO DEL USUARIO]\n"
        "El usuario rechazó explícitamente la acción propuesta diciendo: '{user_response}'\n\n"
        "IMPORTANTE: Esto es un RECHAZO DEL USUARIO, NO un error técnico.\n"
        "Respuesta esperada:\n"
        "- Confirma de forma concisa (p. ej. 'Sin problema')\n"
        "- Pregunta qué desea hacer en su lugar\n"
        "- NO menciones ningún problema técnico, error del sistema ni indisponibilidad del servicio"
    ),
    "de": (
        "[BENUTZERABLEHNUNG]\n"
        "Der Benutzer hat die vorgeschlagene Aktion ausdrücklich abgelehnt und gesagt: '{user_response}'\n\n"
        "WICHTIG: Dies ist eine BENUTZERABLEHNUNG, KEIN technischer Fehler.\n"
        "Erwartete Antwort:\n"
        "- Bestätige knapp (z. B. 'Kein Problem')\n"
        "- Frage, was stattdessen getan werden soll\n"
        "- Erwähne KEIN technisches Problem, keinen Systemfehler und keine Dienstunterbrechung"
    ),
    "it": (
        "[RIFIUTO UTENTE]\n"
        "L'utente ha esplicitamente rifiutato l'azione proposta dicendo: '{user_response}'\n\n"
        "IMPORTANTE: Questo è un RIFIUTO UTENTE, NON un errore tecnico.\n"
        "Risposta attesa:\n"
        "- Conferma in modo conciso (es. 'Nessun problema')\n"
        "- Chiedi cosa desidera fare invece\n"
        "- NON menzionare alcun problema tecnico, errore di sistema o indisponibilità del servizio"
    ),
    "zh-CN": (
        "[用户拒绝]\n"
        "用户明确拒绝了建议的操作，并说：'{user_response}'\n\n"
        "重要提示：这是用户拒绝，不是技术错误。\n"
        "期望的回应：\n"
        "- 简洁地确认（例如“没问题”）\n"
        "- 询问用户想要改为做什么\n"
        "- 不要提及任何技术问题、系统错误或服务不可用"
    ),
}


# Fallback summary shown when a HITL action is rejected without an explicit
# (already-localized) message. Fed to the response node's status summaries.
_USER_REFUSED_ACTION: dict[str, str] = {
    "fr": "L'utilisateur a refusé cette action.",
    "en": "The user refused this action.",
    "es": "El usuario rechazó esta acción.",
    "de": "Der Benutzer hat diese Aktion abgelehnt.",
    "it": "L'utente ha rifiutato questa azione.",
    "zh-CN": "用户拒绝了此操作。",
}

# Said with the card presented again when a change is asked of a draft nothing of which is
# editable (``draft_modifier.is_editable``): the card shows what stands elsewhere — a page's
# own form, a script's hosts, a record about to be deleted.
_DRAFT_NOT_EDITABLE: dict[str, str] = {
    "fr": "Cette carte ne se modifie pas ici : elle montre exactement ce qui serait fait. Veux-tu y répondre telle quelle, ou l'annuler et me redemander avec le changement voulu ?",
    "en": "This card cannot be changed here: it shows exactly what would be done. Will you answer it as it is, or cancel it and ask me again with the change you want?",
    "es": "Esta tarjeta no se puede modificar aquí: muestra exactamente lo que se haría. ¿Quieres responderla tal como está, o cancelarla y volver a pedírmelo con el cambio que deseas?",
    "de": "Diese Karte lässt sich hier nicht ändern: Sie zeigt genau, was getan würde. Möchtest du sie so beantworten, wie sie ist, oder sie abbrechen und mich mit der gewünschten Änderung erneut bitten?",
    "it": "Questa scheda non si può modificare qui: mostra esattamente ciò che verrebbe fatto. Vuoi rispondere così com'è, oppure annullarla e richiedermelo con la modifica desiderata?",
    "zh-CN": "这张卡片无法在此修改：它显示的正是将要执行的内容。你要按原样答复，还是取消后带上想要的修改重新告诉我？",
}


# Said with the card presented again when an edit asked of it was not applied (ADR-132,
# 2026-12-10): the draft cannot hold what the edit would give. Keyed by the refusal's code
# (``services/hitl/draft_edit_rules.EditRefusal``). The card stays as it was.
_DRAFT_EDIT_REFUSED: dict[str, dict[str, str]] = {
    "too_long": {
        "fr": "La nouvelle version dépasserait la longueur permise ici ({limit} caractères) : je garde la carte telle qu'elle était. Veux-tu une version plus courte ?",
        "en": "The new version would be longer than this card allows ({limit} characters): I am keeping the card as it was. Would you like a shorter version?",
        "es": "La nueva versión superaría la longitud permitida aquí ({limit} caracteres): mantengo la tarjeta como estaba. ¿Quieres una versión más corta?",
        "de": "Die neue Fassung wäre länger, als diese Karte erlaubt ({limit} Zeichen): Ich lasse die Karte, wie sie war. Möchtest du eine kürzere Fassung?",
        "it": "La nuova versione supererebbe la lunghezza consentita qui ({limit} caratteri): lascio la scheda com'era. Vuoi una versione più breve?",
        "zh-CN": "新版本会超过这里允许的长度（{limit} 个字符）：我保留卡片原样。要一个更短的版本吗？",
    },
    "secret_like": {
        "fr": "Ce texte ressemble à un code ou à un mot de passe : je n'en envoie jamais par SMS, envoie-le depuis ton téléphone. Je garde la carte telle qu'elle était.",
        "en": "This text looks like a code or a password: I never send one by SMS, so send it from your phone. I am keeping the card as it was.",
        "es": "Este texto parece un código o una contraseña: nunca envío uno por SMS, envíalo desde tu teléfono. Mantengo la tarjeta como estaba.",
        "de": "Dieser Text sieht nach einem Code oder Passwort aus: So etwas sende ich nie per SMS, schick es von deinem Telefon. Ich lasse die Karte, wie sie war.",
        "it": "Questo testo sembra un codice o una password: non ne invio mai via SMS, invialo dal tuo telefono. Lascio la scheda com'era.",
        "zh-CN": "这段文字像是验证码或密码：我从不通过短信发送这类内容，请用你的手机发送。我保留卡片原样。",
    },
    "range_too_small": {
        "fr": "Ces lignes ne tiendraient pas dans les cellules que nomme la carte : je la garde telle qu'elle était. Veux-tu moins de lignes ou de colonnes ? Pour d'autres cellules, annule et redemande-moi.",
        "en": "These rows would not fit in the cells the card names: I am keeping it as it was. Would you like fewer rows or columns? For other cells, cancel and ask me again.",
        "es": "Estas filas no cabrían en las celdas que indica la tarjeta: la mantengo como estaba. ¿Quieres menos filas o columnas? Para otras celdas, cancela y vuelve a pedírmelo.",
        "de": "Diese Zeilen würden nicht in die Zellen passen, die die Karte nennt: Ich lasse sie, wie sie war. Möchtest du weniger Zeilen oder Spalten? Für andere Zellen brich ab und bitte mich erneut.",
        "it": "Queste righe non entrerebbero nelle celle indicate dalla scheda: la lascio com'era. Vuoi meno righe o colonne? Per altre celle, annulla e richiedimelo.",
        "zh-CN": "这些行放不进卡片指定的单元格：我保留卡片原样。要减少行或列吗？如果要换单元格，请取消后重新告诉我。",
    },
    "not_applied": {
        "fr": "Je n'ai pas pu appliquer cette modification : ce qu'elle donnerait n'est pas valable pour cette carte. Je la garde telle qu'elle était. Précise ce que tu veux changer, ou annule et redemande-moi.",
        "en": "I could not apply this change: what it would give is not valid for this card. I am keeping it as it was. Tell me exactly what to change, or cancel and ask me again.",
        "es": "No he podido aplicar este cambio: lo que daría no es válido para esta tarjeta. La mantengo como estaba. Dime exactamente qué cambiar, o cancela y vuelve a pedírmelo.",
        "de": "Ich konnte diese Änderung nicht übernehmen: Das Ergebnis wäre für diese Karte nicht gültig. Ich lasse sie, wie sie war. Sag mir genau, was sich ändern soll, oder brich ab und bitte mich erneut.",
        "it": "Non ho potuto applicare questa modifica: ciò che darebbe non è valido per questa scheda. La lascio com'era. Dimmi esattamente cosa cambiare, oppure annulla e richiedimelo.",
        "zh-CN": "我无法应用这项修改：修改后的内容对这张卡片无效。我保留卡片原样。请明确告诉我要改什么，或者取消后重新告诉我。",
    },
}

# Said when a correction names a calendar the event does not go in (ADR-132, amendment
# 2026-12-25): it stays where it was, and the person is told. The names are written as data.
_DRAFT_CALENDAR_UNMATCHED: dict[str, str] = {
    "fr": "« {asked} » ne correspond pas à un agenda précis où je peux écrire : l'événement reste dans « {kept} ». Je peux écrire dans : {names}.",
    "en": "“{asked}” does not match one specific calendar I can write to: the event stays in “{kept}”. I can write to: {names}.",
    "es": "«{asked}» no corresponde a un calendario concreto en el que pueda escribir: el evento se queda en «{kept}». Puedo escribir en: {names}.",
    "de": "„{asked}“ entspricht keinem bestimmten Kalender, in den ich schreiben kann: Der Termin bleibt in „{kept}“. Ich kann in diese Kalender schreiben: {names}.",
    "it": "«{asked}» non corrisponde a un calendario preciso in cui posso scrivere: l'evento resta in «{kept}». Posso scrivere in: {names}.",
    "zh-CN": "“{asked}”无法对应到我可以写入的某个具体日历：活动仍保留在“{kept}”。我可以写入的日历：{names}。",
}
_DRAFT_CALENDAR_FIXED: dict[str, str] = {
    "fr": "Je ne peux pas changer d'agenda depuis cette carte : annule-la et redemande-moi en nommant l'agenda voulu.",
    "en": "I cannot change the calendar from this card: cancel it and ask me again, naming the calendar you want.",
    "es": "No puedo cambiar de calendario desde esta tarjeta: cancélala y vuelve a pedírmelo indicando el calendario que quieres.",
    "de": "Von dieser Karte aus kann ich den Kalender nicht wechseln: Brich sie ab und bitte mich erneut darum, mit dem gewünschten Kalender.",
    "it": "Non posso cambiare calendario da questa scheda: annullala e richiedimelo indicando il calendario che vuoi.",
    "zh-CN": "我无法在这张卡片上更换日历：请取消这张卡片，然后重新告诉我，并说明想用哪个日历。",
}
_DRAFT_CALENDAR_STAYS: dict[str, str] = {
    "fr": "Un événement déjà créé reste dans son agenda : je ne sais pas le déplacer vers un autre.",
    "en": "An event that already exists stays in its calendar: I cannot move it to another one.",
    "es": "Un evento ya creado se queda en su calendario: no puedo moverlo a otro.",
    "de": "Ein bereits angelegter Termin bleibt in seinem Kalender: Ich kann ihn nicht in einen anderen verschieben.",
    "it": "Un evento già creato resta nel suo calendario: non posso spostarlo in un altro.",
    "zh-CN": "已创建的活动会留在原来的日历中：我无法把它移到另一个日历。",
}

# Said with the card presented again when an edit changed nothing of it: with what this
# card lets a person change (``_DRAFT_EDITABLE_THINGS``), or in general for a card with
# no list of its own.
_DRAFT_EDIT_CHANGED_NOTHING: dict[str, str] = {
    "fr": "Je n'ai rien changé à cette carte : ici, je peux modifier {things}. Dis-moi précisément quoi changer ; pour le reste, annule et redemande-moi.",
    "en": "I changed nothing on this card: here, I can change {things}. Tell me exactly what to change; for anything else, cancel and ask me again.",
    "es": "No he cambiado nada en esta tarjeta: aquí puedo modificar {things}. Dime exactamente qué cambiar; para lo demás, cancela y vuelve a pedírmelo.",
    "de": "Ich habe an dieser Karte nichts geändert: Hier kann ich {things} ändern. Sag mir genau, was sich ändern soll; für alles andere brich ab und bitte mich erneut.",
    "it": "Non ho cambiato nulla in questa scheda: qui posso modificare {things}. Dimmi esattamente cosa cambiare; per il resto, annulla e richiedimelo.",
    "zh-CN": "这张卡片我没有做任何修改：在这里我可以修改{things}。请明确告诉我要改什么；其他内容请取消后重新告诉我。",
}

_DRAFT_EDIT_CHANGED_NOTHING_GENERAL: dict[str, str] = {
    "fr": "Je n'ai rien changé à cette carte : je n'ai pas su quoi modifier avec cette demande. Dis-moi précisément quoi changer, ou réponds à la carte telle qu'elle est.",
    "en": "I changed nothing on this card: I could not tell what to change from this request. Tell me exactly what to change, or answer the card as it is.",
    "es": "No he cambiado nada en esta tarjeta: no he sabido qué modificar con esta petición. Dime exactamente qué cambiar, o responde a la tarjeta tal como está.",
    "de": "Ich habe an dieser Karte nichts geändert: Aus dieser Bitte ging nicht hervor, was sich ändern soll. Sag mir genau, was sich ändern soll, oder beantworte die Karte, wie sie ist.",
    "it": "Non ho cambiato nulla in questa scheda: da questa richiesta non ho capito cosa modificare. Dimmi esattamente cosa cambiare, oppure rispondi alla scheda così com'è.",
    "zh-CN": "这张卡片我没有做任何修改：我没能从这个请求中看出要改什么。请明确告诉我要改什么，或者按原样答复这张卡片。",
}

# What an instruction can change on each card held to its own tool's rules
# (``draft_edit_rules.EDIT_CONTRACTS``), worded as the card itself names it.
_DRAFT_EDITABLE_THINGS: dict[str, dict[str, str]] = {
    "fr": {
        "sms": "le message",
        "phone_call": "l'objectif de l'appel",
        "scheduled_action": "le titre, la planification ou l'instruction",
        "vacation_responder": "l'objet, le message ou les dates",
        "email_filter": "les critères (expéditeur, objet, requête), l'archivage ou le marquage comme lu",
        "document_append": "le texte",
        "document_replace": "le texte",
        "spreadsheet_write": "les lignes à écrire",
    },
    "en": {
        "sms": "the message",
        "phone_call": "the call's objective",
        "scheduled_action": "the title, the schedule or the instruction",
        "vacation_responder": "the subject, the message or the dates",
        "email_filter": "the criteria (sender, subject, query), archiving or marking as read",
        "document_append": "the text",
        "document_replace": "the text",
        "spreadsheet_write": "the rows to write",
    },
    "es": {
        "sms": "el mensaje",
        "phone_call": "el objetivo de la llamada",
        "scheduled_action": "el título, la planificación o la instrucción",
        "vacation_responder": "el asunto, el mensaje o las fechas",
        "email_filter": "los criterios (remitente, asunto, consulta), el archivado o el marcado como leído",
        "document_append": "el texto",
        "document_replace": "el texto",
        "spreadsheet_write": "las filas que se escribirán",
    },
    "de": {
        "sms": "die Nachricht",
        "phone_call": "das Ziel des Anrufs",
        "scheduled_action": "den Titel, den Zeitplan oder die Anweisung",
        "vacation_responder": "den Betreff, die Nachricht oder die Daten",
        "email_filter": "die Kriterien (Absender, Betreff, Suchanfrage), das Archivieren oder das Markieren als gelesen",
        "document_append": "den Text",
        "document_replace": "den Text",
        "spreadsheet_write": "die zu schreibenden Zeilen",
    },
    "it": {
        "sms": "il messaggio",
        "phone_call": "l'obiettivo della chiamata",
        "scheduled_action": "il titolo, la pianificazione o l'istruzione",
        "vacation_responder": "l'oggetto, il messaggio o le date",
        "email_filter": "i criteri (mittente, oggetto, query), l'archiviazione o il contrassegno come letto",
        "document_append": "il testo",
        "document_replace": "il testo",
        "spreadsheet_write": "le righe da scrivere",
    },
    "zh-CN": {
        "sms": "消息内容",
        "phone_call": "通话目的",
        "scheduled_action": "标题、时间安排或指令",
        "vacation_responder": "主题、消息内容或日期",
        "email_filter": "筛选条件（发件人、主题、查询）、归档或标记为已读",
        "document_append": "文本内容",
        "document_replace": "文本内容",
        "spreadsheet_write": "要写入的行",
    },
}


class HitlResumeMessage(str, Enum):
    """Static messages emitted while classifying a reply to a HITL interrupt.

    These fire when the LLM classifier produces no usable question of its own
    (demoted EDIT, ambiguous answer). They are STREAMED VERBATIM to the user —
    ``draft_critique`` re-presents the draft with this text — so they must be in
    the user's language, not the developer's.
    """

    #: Draft critique: the user asked for a change but named no value.
    CLARIFY_WHAT_TO_CHANGE = "clarify_what_to_change"
    #: Bulk (FOR_EACH) confirmation: unusable answer, the batch is not run.
    AMBIGUOUS_CANCELLED = "ambiguous_cancelled"
    #: Plan-level approval: unusable answer, the user is asked to restate.
    AMBIGUOUS_SPECIFY = "ambiguous_specify"


_RESUME_MESSAGES: dict[HitlResumeMessage, dict[str, str]] = {
    HitlResumeMessage.CLARIFY_WHAT_TO_CHANGE: {
        "fr": "Tu veux modifier quelque chose ? Peux-tu préciser exactement quoi ?",
        "en": "Do you want to change something? Can you tell me exactly what?",
        "es": "¿Quieres cambiar algo? ¿Puedes decirme exactamente qué?",
        "de": "Möchtest du etwas ändern? Kannst du mir genau sagen, was?",
        "it": "Vuoi modificare qualcosa? Puoi dirmi esattamente cosa?",
        "zh-CN": "你想修改什么吗？可以具体说明是哪里吗？",
    },
    HitlResumeMessage.AMBIGUOUS_CANCELLED: {
        "fr": "Réponse ambiguë — opération annulée.",
        "en": "Ambiguous answer — operation cancelled.",
        "es": "Respuesta ambigua — operación cancelada.",
        "de": "Mehrdeutige Antwort — Vorgang abgebrochen.",
        "it": "Risposta ambigua — operazione annullata.",
        "zh-CN": "回答不明确 — 操作已取消。",
    },
    HitlResumeMessage.AMBIGUOUS_SPECIFY: {
        "fr": "Réponse ambiguë, précise ta demande.",
        "en": "Ambiguous answer, please specify your request.",
        "es": "Respuesta ambigua, especifica tu solicitud.",
        "de": "Mehrdeutige Antwort, bitte präzisiere deine Anfrage.",
        "it": "Risposta ambigua, precisa la tua richiesta.",
        "zh-CN": "回答不明确，请说明你的请求。",
    },
}


class HitlMessages:
    """
    Centralized HITL message provider.

    Provides all translated strings for HITL interactions across all 6 languages.
    Every language is read through ``resolve_language`` (ADR-323).

    Example:
        >>> HitlMessages.get_fallback(HitlMessageType.PLAN_APPROVAL, "de")
        "Dieser Plan erfordert deine Genehmigung. Bestätigst du, um fortzufahren?"
    """

    @staticmethod
    def get_fallback(message_type: HitlMessageType, language: str) -> str:
        """
        Get fallback message for HITL interaction type.

        Args:
            message_type: Type of HITL interaction
            language: Language code (fr, en, es, de, it, zh-CN)

        Returns:
            Fallback message in requested language
        """
        lang = resolve_language(language)
        messages = _FALLBACK_MESSAGES.get(message_type, {})
        return messages.get(lang, messages.get("en", ""))

    @staticmethod
    def get_reformulation(kind: ReformulationKind, language: str, **params: object) -> str:
        """Localized reformulated user intent for a HITL EDIT.

        Args:
            kind: Reformulation kind (a :class:`ReformulationKind` member).
            language: User language code (any spelling; normalized internally).
            **params: Template values (``value`` and/or ``tool``).

        Returns:
            The localized reformulation in the user's language.
        """
        lang = resolve_language(language)
        # Direct indexing (not .get): a ReformulationKind always has an entry —
        # the exhaustiveness test guards this, so a missing kind fails loudly in
        # CI rather than silently returning an empty message.
        templates = _REFORMULATION_TEMPLATES[kind]
        template = templates.get(lang, templates["en"])
        return template.format(**params)

    @staticmethod
    def get_reject_enriched_message(user_response: str, language: str) -> str:
        """Localized enriched HumanMessage injected on a tool-level REJECT.

        Args:
            user_response: The user's raw refusal utterance (embedded verbatim).
            language: User language code (any spelling; normalized internally).

        Returns:
            The localized refusal-steering message in the user's language.
        """
        lang = resolve_language(language)
        template = _REJECT_ENRICHED_MESSAGE.get(lang, _REJECT_ENRICHED_MESSAGE["en"])
        return template.format(user_response=user_response)

    @staticmethod
    def get_resume_message(message: HitlResumeMessage, language: str) -> str:
        """Localized static message for a HITL resume classification outcome.

        Args:
            message: Which message; see :class:`HitlResumeMessage`.
            language: User language code (any spelling; normalized internally).

        Returns:
            The message in the user's language, English if that language is
            somehow absent.

        Raises:
            KeyError: If ``message`` has no entry — loud on purpose; a silent
                empty string would ship an invisible blank question. Both the
                enum coverage and the six-language coverage are asserted in CI.
        """
        lang = resolve_language(language)
        templates = _RESUME_MESSAGES[message]
        return templates.get(lang, templates["en"])

    @staticmethod
    def get_user_refused_action(language: str) -> str:
        """Localized fallback summary for a HITL action the user rejected.

        Args:
            language: User language code (any spelling; normalized internally).

        Returns:
            The localized "user refused this action" sentence.
        """
        lang = resolve_language(language)
        return _USER_REFUSED_ACTION.get(lang, _USER_REFUSED_ACTION["en"])

    @staticmethod
    def get_draft_not_editable(language: str) -> str:
        """What is said when a change is asked of a draft nothing of which is editable.

        Shown with the card presented again (``hitl_dispatch_node``): the card states what
        stands elsewhere, so the way to change it is to cancel and ask again.

        Args:
            language: User language code (any spelling; normalized internally).

        Returns:
            The localized sentence, ending on the question it leaves the person with.
        """
        return _DRAFT_NOT_EDITABLE[resolve_language(language)]

    @staticmethod
    def get_draft_edit_refused(reason: str, language: str, *, limit: int | None = None) -> str:
        """What is said when an edit asked of a card is refused: the card stays as it was.

        Args:
            reason: The refusal's code (a ``draft_edit_rules.EditRefusal`` value).
            language: User language code (any spelling; normalized internally).
            limit: The bound the edit crossed, for the refusal that names one.

        Returns:
            The localized sentence.
        """
        return _DRAFT_EDIT_REFUSED[str(reason)][resolve_language(language)].format(limit=limit)

    @staticmethod
    def get_draft_edit_changed_nothing(draft_type: str, language: str) -> str:
        """What is said when an edit changed nothing of a card.

        Args:
            draft_type: The draft's type: a card held to its tool's rules names what it
                lets a person change; any other is answered in general.
            language: User language code (any spelling; normalized internally).

        Returns:
            The localized sentence.
        """
        lang = resolve_language(language)
        things = _DRAFT_EDITABLE_THINGS[lang].get(draft_type)
        if things is None:
            return _DRAFT_EDIT_CHANGED_NOTHING_GENERAL[lang]
        return _DRAFT_EDIT_CHANGED_NOTHING[lang].format(things=things)

    @staticmethod
    def get_draft_calendar_unmatched(language: str, *, asked: str, kept: str, names: str) -> str:
        """What is said when a correction names no calendar the event can go in, or several.

        Args:
            language: User language code (any spelling; normalized internally).
            asked: The calendar named, already written as data.
            kept: The calendar the event stays in, already written as data.
            names: The calendars it can go in, already written as data.

        Returns:
            The localized sentence.
        """
        return _DRAFT_CALENDAR_UNMATCHED[resolve_language(language)].format(
            asked=asked, kept=kept, names=names
        )

    @staticmethod
    def get_draft_calendar_fixed(language: str) -> str:
        """What is said when this card cannot change the calendar its event goes in.

        Args:
            language: User language code (any spelling; normalized internally).

        Returns:
            The localized sentence, with what to do instead.
        """
        return _DRAFT_CALENDAR_FIXED[resolve_language(language)]

    @staticmethod
    def get_draft_calendar_stays(language: str) -> str:
        """What is said when a correction would move an event that exists to another calendar.

        Args:
            language: User language code (any spelling; normalized internally).

        Returns:
            The localized sentence.
        """
        return _DRAFT_CALENDAR_STAYS[resolve_language(language)]

    @staticmethod
    def get_draft_sequence_position(index: int, total: int, language: str) -> str:
        """The line that opens the question of a draft asked as one of several.

        ADR-288: independent drafts of one turn are reviewed one at a time;
        the person is told where they stand, in their language.

        Args:
            index: 1-based position of the draft in the sequence.
            total: Number of drafts in the sequence.
            language: Language code (fr, en, es, de, it, zh-CN).

        Returns:
            The translated, emphasised position line.
        """
        lang = resolve_language(language)
        template = _DRAFT_SEQUENCE_POSITION.get(lang, _DRAFT_SEQUENCE_POSITION["en"])
        return template.format(index=index, total=total)

    @staticmethod
    def get_draft_sequence_summary(count: int, language: str) -> str:
        """The title of the list a person reads before the first card of a sequence.

        ADR-289: the turn prepared several independent drafts; before the first
        is asked, the person is shown what is coming. Always plural — a
        sequence has two drafts or more.

        Args:
            count: Number of drafts in the sequence.
            language: Language code (fr, en, es, de, it, zh-CN).

        Returns:
            The translated, emphasised title.
        """
        lang = resolve_language(language)
        template = _DRAFT_SEQUENCE_SUMMARY.get(lang, _DRAFT_SEQUENCE_SUMMARY["en"])
        return template.format(count=count)

    @staticmethod
    def get_clarification_header(language: str) -> str:
        """
        Get clarification multi-question header.

        Args:
            language: Language code

        Returns:
            Translated header for multiple clarification questions
        """
        lang = resolve_language(language)
        return _CLARIFICATION_HEADERS.get(lang, _CLARIFICATION_HEADERS["en"])

    @staticmethod
    def get_draft_emoji(draft_type: str) -> str:
        """
        Get emoji for draft type.

        Delegates to the centralized draft display registry (ADR-085).

        Args:
            draft_type: Type of draft (email, event, contact, etc.)

        Returns:
            Emoji string for the draft type, or ``""`` for unknown types.
        """
        # Local import keeps i18n_hitl free of cross-domain imports at module load.
        from src.domains.agents.drafts.display import get_draft_emoji as _get

        return _get(draft_type)

    @staticmethod
    def format_clarification_questions(
        questions: list[str],
        language: str,
    ) -> str:
        """
        Format multiple clarification questions into a single message.

        Args:
            questions: List of clarification questions
            language: Language code

        Returns:
            Formatted question string with numbered list
        """
        if not questions:
            return HitlMessages.get_fallback(HitlMessageType.CLARIFICATION, language)

        if len(questions) == 1:
            return questions[0]

        # Multiple questions: a Markdown ordered list under its header.
        header = HitlMessages.get_clarification_header(language)
        formatted_questions = "\n".join([f"{i + 1}. {q}" for i, q in enumerate(questions)])

        return f"{header}\n\n{formatted_questions}"

    @staticmethod
    def format_disambiguation_question(
        query: str, options: list[str], language: str, *, reask: bool = False, found: bool = False
    ) -> str:
        """The question asking which shown item a description designates (ADR-367).

        Args:
            query: The words the person designated the item with, ready to draw.
            options: One line per option, in order, ready to draw (escaped by
                the caller: they quote third parties).
            language: Language code (fr, en, es, de, it, zh-CN, or a variant).
            reask: True when the previous answer named no option.
            found: True when the options were FOUND by a lookup the plan acts
                on rather than shown: the header then names no description.

        Returns:
            The header, the numbered options and how to answer.

        Example output (en):
            Several of the items shown match “Marc”:

            **1.** Marc <marc@example.com> · Photos · Tuesday 15 September
            **2.** Marc <marc@example.com> · Invoice · Monday 14 September

            Which one? Give its number (e.g. 1, 2…), “none” if it is none of
            them, or “cancel”.
        """
        lang = resolve_language(language)
        if not options:
            return HitlMessages.get_fallback(HitlMessageType.ENTITY_DISAMBIGUATION, language)
        header = (
            _DISAMBIGUATION_FOUND_ENTITIES[lang]
            if found
            else _DISAMBIGUATION_MULTIPLE_ENTITIES[lang].format(query=query)
        )
        if reask:
            header = f"{_DISAMBIGUATION_NOT_UNDERSTOOD[lang]}\n\n{header}"
        choices = "\n".join(f"**{i}.** {line}" for i, line in enumerate(options, 1))
        none, cancel = DISAMBIGUATION_ANSWER_WORDS[lang]
        prompt = _DISAMBIGUATION_CHOICE_PROMPT[lang].format(none=none, cancel=cancel)
        return f"{header}\n\n{choices}{prompt}"

    # =========================================================================
    # INSUFFICIENT CONTENT METHODS
    # =========================================================================

    @staticmethod
    def get_insufficient_content_question(domain: str, language: str) -> str:
        """
        Get clarification question for insufficient content.

        Used when a mutation tool is called without sufficient content parameters
        (e.g., "send email to marie" without body/subject).

        Args:
            domain: Domain identifier (email, event, task, contact)
            language: Language code (fr, en, es, de, it, zh-CN)

        Returns:
            Translated clarification question

        Example:
            >>> HitlMessages.get_insufficient_content_question("email", "en")
            'What would you like to write in this email?'
        """
        lang = resolve_language(language)

        # Check domain-specific questions
        domain_questions = _INSUFFICIENT_CONTENT_QUESTIONS.get(domain, {})
        if domain_questions:
            return domain_questions.get(lang, domain_questions.get("en", ""))

        # Fallback to generic question
        return _INSUFFICIENT_CONTENT_GENERIC.get(lang, _INSUFFICIENT_CONTENT_GENERIC["en"])

    @staticmethod
    def get_semantic_issue_question(issue_type: str, language: str) -> str:
        """Get the clarification question to ask for a semantic issue.

        Used when a mutation plan exhausted its auto-replans: the user is asked
        to unblock the turn. NEVER surface the issue's own ``description`` —
        those are English technical literals meant for the trace and the replan
        prompt (prod 2026-08-02: "for_each pattern issue detected" was shown to
        a French account).

        Args:
            issue_type: ``SemanticIssueType`` value (e.g. "cardinality_mismatch").
            language: Language code (fr, en, es, de, it, zh-CN, or a variant).

        Returns:
            A localized question. Falls back to the generic clarification
            question for an unmapped type, so the user is never left with an
            empty prompt — a boot assert keeps that path unreachable for known
            types.

        Example:
            >>> HitlMessages.get_semantic_issue_question("cardinality_mismatch", "en")
            'Should I do this for every matching item, or just one?'
        """
        lang = resolve_language(language)
        entry = _SEMANTIC_ISSUE_QUESTIONS.get(issue_type)
        if entry:
            return entry.get(lang, entry["en"])

        return _INSUFFICIENT_CONTENT_GENERIC.get(lang, _INSUFFICIENT_CONTENT_GENERIC["en"])

    @staticmethod
    def get_content_too_long_question(length: int, max_chars: int, language: str) -> str:
        """Ask the user to shorten (or delegate summarizing) oversize content.

        Used when the plan validator recorded a ``length > max`` constraint
        violation and the mutation plan exhausted its auto-replans: the bound
        cannot be auto-repaired (truncating the user's own text would invent
        intent), so the user is told the exact numbers and offered a way out.

        Args:
            length: Measured character count of the rejected content.
            max_chars: The enforced limit (settings-driven, e.g.
                ``peers_message_max_chars``).
            language: Language code (fr, en, es, de, it, zh-CN, or a variant).

        Returns:
            A localized question carrying both numbers verbatim.

        Example:
            >>> HitlMessages.get_content_too_long_question(6149, 2000, "en")
            'The content is 6149 characters long, but the limit is 2000. ...'
        """
        lang = resolve_language(language)
        template = _CONTENT_TOO_LONG_QUESTION.get(lang, _CONTENT_TOO_LONG_QUESTION["en"])
        return template.format(length=length, max=max_chars)

    @staticmethod
    def assert_semantic_issue_questions_coverage() -> None:
        """Fail fast when the question table and ``SemanticIssueType`` disagree.

        ADR-085 pattern, checked in BOTH directions. A missing entry silently
        degrades the safety-net clarification to a generic question — the very
        vagueness this table replaced, and invisible until a user hits it. An
        entry keyed on something the enum never yields is dead weight that reads
        as coverage: the enum declares ``MISSING_DEPENDENCY`` and
        ``AMBIGUOUS_INTENT`` as ALIASES of ``ghost_dependency`` /
        ``dangerous_ambiguity``, so a table keyed on the alias NAME can never be
        reached — which is exactly how this table was first written.

        Raises:
            AssertionError: A type has no entry, an entry has no matching type,
                or an entry misses a language.
        """
        from src.domains.agents.orchestration.validation_models import SemanticIssueType

        expected_languages = set(SUPPORTED_LANGUAGES)
        # `SemanticIssueType` iterates over CANONICAL members only; aliases share
        # their target's value, so this set is exactly what reaches the lookup.
        known_values = {issue.value for issue in SemanticIssueType}

        missing_types = sorted(known_values - set(_SEMANTIC_ISSUE_QUESTIONS))
        assert not missing_types, (
            f"SemanticIssueType(s) without a clarification question: {missing_types}. "
            f"Add them to _SEMANTIC_ISSUE_QUESTIONS in i18n_hitl."
        )

        unreachable = sorted(set(_SEMANTIC_ISSUE_QUESTIONS) - known_values)
        assert not unreachable, (
            f"Clarification questions no SemanticIssueType can yield: {unreachable}. "
            f"An enum ALIAS is not a key — use the value it aliases."
        )

        incomplete = {
            issue_type: sorted(expected_languages - set(entry))
            for issue_type, entry in _SEMANTIC_ISSUE_QUESTIONS.items()
            if expected_languages - set(entry)
        }
        assert not incomplete, (
            f"Clarification questions missing languages: {incomplete}. "
            f"A user on a missing language would silently get another one."
        )

    @staticmethod
    def get_insufficient_content_patterns(domain: str) -> list[str]:
        """
        Get detection patterns for insufficient content by domain.

        These patterns help detect when a user request lacks content.
        All supported languages are included in the pattern list.

        Args:
            domain: Domain identifier (email, event, task, contact)

        Returns:
            List of detection patterns across all languages

        Example:
            >>> patterns = HitlMessages.get_insufficient_content_patterns("email")
            >>> "envoie un email à" in patterns
            True
            >>> "send email to" in patterns
            True
        """
        return _INSUFFICIENT_CONTENT_PATTERNS.get(domain, [])

    @staticmethod
    def get_field_question(domain: str, field: str, language: str) -> str:
        """
        Get field-specific clarification question.

        Used in multi-turn clarification flow to ask for specific missing fields
        in priority order.

        Args:
            domain: Domain identifier (email, event, task, contact)
            field: Field identifier (recipient, subject, body, title, etc.)
            language: Language code (fr, en, es, de, it, zh-CN)

        Returns:
            Translated field-specific question

        Example:
            >>> HitlMessages.get_field_question("email", "recipient", "en")
            'Who do you want to send this email to?'
            >>> HitlMessages.get_field_question("task", "priority", "en")
            'What is the priority of this task?'
        """
        lang = resolve_language(language)
        key = f"{domain}.{field}"

        field_questions = _INSUFFICIENT_CONTENT_FIELD_QUESTIONS.get(key, {})
        if field_questions:
            return field_questions.get(lang, field_questions.get("en", ""))

        # Fallback to domain-level question
        return HitlMessages.get_insufficient_content_question(domain, language)

    @staticmethod
    def get_field_options(
        domain: str,
        field: str,
        language: str,
    ) -> list[dict[str, str]] | None:
        """
        Get enumerated options for a field with i18n labels.

        For fields with predefined values (like priority), returns the available
        options with translated labels for display.

        Args:
            domain: Domain identifier (email, event, task, contact)
            field: Field identifier (priority, etc.)
            language: Language code (fr, en, es, de, it, zh-CN)

        Returns:
            List of {value, label} dicts if field has options, None otherwise

        Example:
            >>> HitlMessages.get_field_options("task", "priority", "en")
            [
                {"value": "high", "label": "High"},
                {"value": "medium", "label": "Medium"},
                {"value": "low", "label": "Low"},
            ]
            >>> HitlMessages.get_field_options("email", "recipient", "en")
            None
        """
        lang = resolve_language(language)
        key = f"{domain}.{field}"

        field_options = _FIELD_OPTION_LABELS.get(key)
        if not field_options:
            return None

        result = []
        for value, labels in field_options.items():
            label = labels.get(lang, labels.get("en", value))
            result.append({"value": value, "label": label})

        return result

    @staticmethod
    def format_field_question_with_options(
        domain: str,
        field: str,
        language: str,
    ) -> str:
        """
        Format field question with options if applicable.

        For fields with enumerated options, appends the available choices
        to the question, in the reader's list punctuation. The question keeps
        its own: it used to be cut at its « ? » and closed on « ? » after a
        space in every language — « this task ? (High, …) » in English, the
        French no-break space turned ordinary, « ？ ? » in Chinese.

        Args:
            domain: Domain identifier
            field: Field identifier
            language: Language code

        Returns:
            Formatted question string, with options appended if applicable

        Example:
            >>> HitlMessages.format_field_question_with_options("task", "priority", "en")
            'What is the priority of this task? (High, Medium, Low)'
        """
        question = HitlMessages.get_field_question(domain, field, language)
        options = HitlMessages.get_field_options(domain, field, language)

        if options:
            joiner, template = _FIELD_OPTIONS_LIST[resolve_language(language)]
            question += template.format(options=joiner.join(opt["label"] for opt in options))

        return question

    # =========================================================================
    # FOR_EACH CONFIRM METHODS
    # =========================================================================

    @staticmethod
    def get_for_each_confirm_translations(language: str) -> dict[str, str]:
        """
        Get UI translations for for_each bulk operation confirmation dialog.

        Args:
            language: Language code (fr, en, es, de, it, zh-CN)

        Returns:
            Dict with keys: title, items_suffix, items_suffix_one (singular
                          form, zh-CN duplicates the plural per CLDR),
                          confirm_question, act_send, act_create, act_update,
                          act_delete, act_read, act_other (one sentence each,
                          its {items} to fill), operations_header,
                          affected_items, and_more, item_date_connector
        """
        lang = resolve_language(language)
        return _FOR_EACH_CONFIRM_UI.get(lang, _FOR_EACH_CONFIRM_UI["en"])

    @staticmethod
    def get_for_each_edit_translations(language: str) -> dict[str, str]:
        """
        Get UI translations for for_each item exclusion during bulk confirmation.

        Used when user wants to exclude specific items from the bulk operation list
        (e.g., "retire les emails de Guy Savoy").

        Args:
            language: Language code (fr, en, es, de, it, zh-CN)

        Returns:
            Dict with keys: exclude_action, items_excluded, all_items_excluded,
                          filtered_list_header, filter_instruction, no_criteria

        Example:
            >>> HitlMessages.get_for_each_edit_translations("en")
            {
                "exclude_action": "Modify list",
                "items_excluded": "**{count}** item(s) removed from the list.",
                ...
            }
        """
        lang = resolve_language(language)
        return _FOR_EACH_EDIT_UI.get(lang, _FOR_EACH_EDIT_UI["en"])

    @staticmethod
    def format_for_each_items_excluded(count: int, language: str) -> str:
        """
        Format the 'items excluded' message with count.

        Args:
            count: Number of items excluded
            language: Language code

        Returns:
            Formatted message (e.g., "**3** élément(s) retiré(s) de la liste.")
        """
        translations = HitlMessages.get_for_each_edit_translations(language)
        template = translations.get("items_excluded", "**{count}** item(s) removed.")
        return template.format(count=count)

    @staticmethod
    def format_for_each_filtered_header(count: int, language: str) -> str:
        """
        Format the filtered list header with remaining count.

        Args:
            count: Number of items remaining after filter
            language: Language code

        Returns:
            Formatted header (e.g., "Liste mise à jour (5 éléments restants) :")
        """
        translations = HitlMessages.get_for_each_edit_translations(language)
        template = translations.get(
            "filtered_list_header", "Updated list ({count} items remaining):"
        )
        return template.format(count=count)

    # =========================================================================
    # DESTRUCTIVE CONFIRM METHODS
    # =========================================================================

    @staticmethod
    def get_destructive_confirm_translations(language: str) -> dict[str, str]:
        """
        Get UI translations for destructive confirmation dialog.

        Args:
            language: Language code (fr, en, es, de, it, zh-CN)

        Returns:
            Dict with keys: title, affected_items, and_more, default_warning,
            confirm_question, unnamed_item
        """
        lang = resolve_language(language)
        return _DESTRUCTIVE_CONFIRM_UI.get(lang, _DESTRUCTIVE_CONFIRM_UI["en"])

    @staticmethod
    def get_destructive_confirm_title(draft_type: str, language: str) -> str:
        """
        Get action-specific title for destructive confirmation dialog.

        Returns a clear title like "Confirmation de suppression" instead of the
        generic "Confirmation requise", so users understand the type of action.

        Args:
            draft_type: Draft type (e.g., "email_delete", "event", "contact_update")
            language: Language code (fr, en, es, de, it, zh-CN)

        Returns:
            Action-specific title, or generic fallback from _DESTRUCTIVE_CONFIRM_UI.
        """
        lang = resolve_language(language)
        titles = _DESTRUCTIVE_CONFIRM_ACTION_TITLES.get(
            lang, _DESTRUCTIVE_CONFIRM_ACTION_TITLES["en"]
        )
        if draft_type in titles:
            return titles[draft_type]
        # Fallback to generic title
        return HitlMessages.get_destructive_confirm_translations(language)["title"]

    @staticmethod
    def get_destructive_operation_description(
        operation_type: str,
        count: int,
        language: str,
    ) -> str:
        """
        Get localized operation description for destructive confirm.

        Args:
            operation_type: Operation type (delete_emails, delete_contacts, etc.)
            count: Number of affected items
            language: Language code

        Returns:
            Formatted operation description string
        """
        lang = resolve_language(language)
        descriptions = _DESTRUCTIVE_OPERATION_DESCRIPTIONS.get(
            lang, _DESTRUCTIVE_OPERATION_DESCRIPTIONS["en"]
        )
        template = descriptions.get(operation_type, descriptions["unknown"])
        return template.format(count=count)
