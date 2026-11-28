"""What the assistant's weather alert confirmation cards say, in the six languages.

The measures reuse the names a notification states (``METRIC_NAMES``), so a card
and the alert it leads to name a measure the same way. Merged into
``DRAFT_PREVIEW_LABELS`` by ``i18n_drafts``.
"""

from src.core.i18n_types import Language
from src.core.i18n_weather_alerts import METRIC_NAMES

_LANGUAGES: tuple[Language, ...] = ("fr", "en", "es", "de", "it", "zh-CN")

_COPY: dict[str, dict[Language, str]] = {
    "application_field_weather_alerts_enabled": {
        "fr": "Alertes météo",
        "en": "Weather alerts",
        "es": "Alertas meteorológicas",
        "de": "Wetterwarnungen",
        "it": "Allerte meteo",
        "zh-CN": "天气提醒",
    },
    "application_field_weather_alerts_official_level": {
        "fr": "Vigilances officielles à partir de",
        "en": "Official warnings from",
        "es": "Avisos oficiales desde",
        "de": "Amtliche Warnungen ab",
        "it": "Allerte ufficiali da",
        "zh-CN": "官方预警起始级别",
    },
    "application_field_weather_alerts_notify_start_hour": {
        "fr": "Première heure de notification",
        "en": "First notification hour",
        "es": "Primera hora de notificación",
        "de": "Erste Benachrichtigungsstunde",
        "it": "Prima ora di notifica",
        "zh-CN": "通知开始时间",
    },
    "application_field_weather_alerts_notify_end_hour": {
        "fr": "Fin des notifications",
        "en": "Notifications end at",
        "es": "Fin de las notificaciones",
        "de": "Benachrichtigungen enden um",
        "it": "Fine delle notifiche",
        "zh-CN": "通知结束时间",
    },
    "application_weather_alert_preferences_note": {
        "fr": "Ces réglages s'appliquent aux prochaines vérifications ; rien n'est envoyé maintenant.",
        "en": "These settings apply to the next checks; nothing is sent now.",
        "es": "Estos ajustes se aplican a las próximas comprobaciones; no se envía nada ahora.",
        "de": "Diese Einstellungen gelten für die nächsten Prüfungen; jetzt wird nichts gesendet.",
        "it": "Queste impostazioni valgono per i prossimi controlli; ora non viene inviato nulla.",
        "zh-CN": "这些设置将用于后续检查；现在不会发送任何内容。",
    },
    "application_field_weather_alert_rule_to_create": {
        "fr": "Règle à créer",
        "en": "Rule to create",
        "es": "Regla que crear",
        "de": "Zu erstellende Regel",
        "it": "Regola da creare",
        "zh-CN": "要创建的规则",
    },
    "application_weather_alert_rule_create_note": {
        "fr": "LIA vérifiera la météo de tes lieux et te préviendra une fois par événement, dans tes heures de notification (une règle critique passe outre).",
        "en": "LIA will check your places' weather and notify you once per event, within your notification hours (a critical rule overrides them).",
        "es": "LIA comprobará el tiempo de tus lugares y te avisará una vez por evento, dentro de tus horas de notificación (una regla crítica las ignora).",
        "de": "LIA prüft das Wetter an deinen Orten und benachrichtigt dich einmal pro Ereignis innerhalb deiner Benachrichtigungszeiten (eine kritische Regel setzt sich darüber hinweg).",
        "it": "LIA controllerà il meteo dei tuoi luoghi e ti avviserà una volta per evento, entro i tuoi orari di notifica (una regola critica li ignora).",
        "zh-CN": "LIA 会查看你所在地点的天气，在通知时段内每个事件通知一次（关键规则不受时段限制）。",
    },
    "application_field_weather_alert_rule": {
        "fr": "Règle",
        "en": "Rule",
        "es": "Regla",
        "de": "Regel",
        "it": "Regola",
        "zh-CN": "规则",
    },
    "application_weather_alert_rule_update_note": {
        "fr": "La règle modifiée s'applique dès la prochaine vérification.",
        "en": "The changed rule applies from the next check.",
        "es": "La regla modificada se aplica desde la próxima comprobación.",
        "de": "Die geänderte Regel gilt ab der nächsten Prüfung.",
        "it": "La regola modificata vale dal prossimo controllo.",
        "zh-CN": "修改后的规则从下一次检查起生效。",
    },
    "application_field_weather_alert_rule_to_delete": {
        "fr": "Règle à supprimer",
        "en": "Rule to delete",
        "es": "Regla que eliminar",
        "de": "Zu löschende Regel",
        "it": "Regola da eliminare",
        "zh-CN": "要删除的规则",
    },
    "application_weather_alert_rule_delete_note": {
        "fr": "Ce que la règle a déjà notifié reste dans l'historique.",
        "en": "What the rule already notified stays in the history.",
        "es": "Lo que la regla ya notificó permanece en el historial.",
        "de": "Was die Regel bereits gemeldet hat, bleibt im Verlauf.",
        "it": "Ciò che la regola ha già notificato resta nella cronologia.",
        "zh-CN": "该规则已发出的通知仍保留在历史记录中。",
    },
    "application_weather_alert_window_now": {
        "fr": "maintenant",
        "en": "now",
        "es": "ahora",
        "de": "jetzt",
        "it": "adesso",
        "zh-CN": "现在",
    },
    "application_weather_alert_window_next_24h": {
        "fr": "dans les 24 heures",
        "en": "in the next 24 hours",
        "es": "en las próximas 24 horas",
        "de": "in den nächsten 24 Stunden",
        "it": "nelle prossime 24 ore",
        "zh-CN": "未来 24 小时内",
    },
    "application_weather_alert_place_all": {
        "fr": "tous mes lieux",
        "en": "all my places",
        "es": "todos mis lugares",
        "de": "alle meine Orte",
        "it": "tutti i miei luoghi",
        "zh-CN": "我的所有地点",
    },
    "application_weather_alert_place_position": {
        "fr": "ma position actuelle",
        "en": "my current position",
        "es": "mi posición actual",
        "de": "meine aktuelle Position",
        "it": "la mia posizione attuale",
        "zh-CN": "我的当前位置",
    },
    "application_weather_alert_place_home": {
        "fr": "mon domicile",
        "en": "my home",
        "es": "mi casa",
        "de": "mein Zuhause",
        "it": "casa mia",
        "zh-CN": "我的住址",
    },
    "application_weather_alert_severity_info": {
        "fr": "information",
        "en": "information",
        "es": "información",
        "de": "Information",
        "it": "informazione",
        "zh-CN": "信息",
    },
    "application_weather_alert_severity_warning": {
        "fr": "avertissement",
        "en": "warning",
        "es": "advertencia",
        "de": "Warnung",
        "it": "avvertimento",
        "zh-CN": "警告",
    },
    "application_weather_alert_severity_critical": {
        "fr": "critique",
        "en": "critical",
        "es": "crítica",
        "de": "kritisch",
        "it": "critica",
        "zh-CN": "关键",
    },
    "application_weather_alert_paused": {
        "fr": "en pause",
        "en": "paused",
        "es": "en pausa",
        "de": "pausiert",
        "it": "in pausa",
        "zh-CN": "已暂停",
    },
}


def _labels(language: Language) -> dict[str, str]:
    labels = {key: copy[language] for key, copy in _COPY.items()}
    labels.update(
        {
            f"application_weather_alert_metric_{metric}": names[language]
            for metric, names in METRIC_NAMES.items()
        }
    )
    return labels


#: Every label a weather alert confirmation card reads, by language.
WEATHER_ALERT_DRAFT_LABELS: dict[Language, dict[str, str]] = {
    language: _labels(language) for language in _LANGUAGES
}
