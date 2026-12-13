"""Application confirmation vocabulary for the existing draft serializers."""

from typing import NamedTuple

from src.core.i18n_types import Language


class ApplicationDraftCopy(NamedTuple):
    summary: str
    success: str
    cancelled: str
    before: str
    after: str


class ApplicationExportCopy(NamedTuple):
    note: str
    title: str


class ApplicationMemoryPinCopy(NamedTuple):
    note: str
    title: str
    pinned: str
    unpinned: str


class ApplicationMemoryCreationCopy(NamedTuple):
    note: str
    title: str


APPLICATION_DRAFT_COPY: dict[Language, ApplicationDraftCopy] = {
    "en": ApplicationDraftCopy(
        "Change application settings",
        "Application settings saved",
        "Change cancelled",
        "Before",
        "After",
    ),
    "fr": ApplicationDraftCopy(
        "Modifier les réglages de l’application",
        "Réglages de l’application enregistrés",
        "Modification annulée",
        "Avant",
        "Après",
    ),
    "de": ApplicationDraftCopy(
        "Anwendungseinstellungen ändern",
        "Anwendungseinstellungen gespeichert",
        "Änderung abgebrochen",
        "Vorher",
        "Nachher",
    ),
    "es": ApplicationDraftCopy(
        "Cambiar ajustes de la aplicación",
        "Ajustes de la aplicación guardados",
        "Cambio cancelado",
        "Antes",
        "Después",
    ),
    "it": ApplicationDraftCopy(
        "Modificare le impostazioni dell’applicazione",
        "Impostazioni dell’applicazione salvate",
        "Modifica annullata",
        "Prima",
        "Dopo",
    ),
    "zh-CN": ApplicationDraftCopy(
        "更改应用设置", "应用设置已保存", "已取消更改", "更改前", "更改后"
    ),
}


APPLICATION_INTERACTION_WAIT: dict[Language, dict[str, str]] = {
    "fr": {
        "secure": "L’action attend votre réauthentification dans l’interface sécurisée.",
        "device": "L’action attend une confirmation d’exécution du navigateur concerné.",
    },
    "en": {
        "secure": "The action awaits your reauthentication in the secure interface.",
        "device": "The action awaits an execution acknowledgement from the addressed browser.",
    },
    "de": {
        "secure": "Die Aktion wartet auf Ihre erneute Anmeldung in der sicheren Oberfläche.",
        "device": "Die Aktion wartet auf eine Ausführungsbestätigung vom betreffenden Browser.",
    },
    "es": {
        "secure": "La acción espera tu reautenticación en la interfaz segura.",
        "device": "La acción espera una confirmación de ejecución del navegador correspondiente.",
    },
    "it": {
        "secure": "L’azione attende la tua riautenticazione nell’interfaccia sicura.",
        "device": "L’azione attende una conferma di esecuzione dal browser interessato.",
    },
    "zh-CN": {
        "secure": "此操作正在等待您在安全界面中重新验证身份。",
        "device": "此操作正在等待指定浏览器确认执行结果。",
    },
}

APPLICATION_WAITING_COUNT: dict[Language, str] = {
    "fr": "{count} interaction(s) en attente",
    "en": "{count} interaction(s) pending",
    "de": "{count} ausstehende Interaktion(en)",
    "es": "{count} interacción(es) pendiente(s)",
    "it": "{count} interazione/i in attesa",
    "zh-CN": "{count} 项交互等待中",
}

APPLICATION_NOOP_MESSAGES: dict[Language, str] = {
    "en": "The requested settings are already applied; no change was made.",
    "fr": "Les réglages demandés sont déjà appliqués ; aucune modification effectuée.",
    "de": "Die gewünschten Einstellungen sind bereits angewendet; keine Änderung vorgenommen.",
    "es": "Los ajustes solicitados ya están aplicados; no se realizó ningún cambio.",
    "it": "Le impostazioni richieste sono già applicate; nessuna modifica effettuata.",
    "zh-CN": "所请求的设置已生效，未进行任何更改。",
}

APPLICATION_UNAVAILABLE: dict[Language, str] = {
    "en": "This proposal is invalid. Request a new preview.",
    "fr": "Cette proposition est invalide. Demande une nouvelle prévisualisation.",
    "de": "Dieser Vorschlag ist ungültig. Fordere eine neue Vorschau an.",
    "es": "Esta propuesta no es válida. Solicita una nueva vista previa.",
    "it": "Questa proposta non è valida. Richiedi una nuova anteprima.",
    "zh-CN": "此提议无效。请重新请求预览。",
}


_APPLICATION_FIELD_NAMES = (
    "timezone",
    "language",
    "personality_id",
    "theme",
    "color_theme",
    "icon_style",
    "font_family",
    "font_size",
    "image_generation_enabled",
    "image_generation_default_quality",
    "image_generation_default_size",
    "image_generation_output_format",
    "image_generation_prompt_enhancement",
    "document_illustrations",
    "document_animations",
    "exchange_rhythm",
    "mcp_hitl_required",
    "full_name",
    "picture_url",
    "theme_light_start_minute",
    "theme_dark_start_minute",
)

APPLICATION_FIELD_LABELS: dict[Language, dict[str, str]] = {
    "en": dict(
        zip(
            _APPLICATION_FIELD_NAMES,
            (
                "Timezone",
                "Language",
                "Personality",
                "Theme",
                "Colour theme",
                "Icon style",
                "Font",
                "Font size (px)",
                "Image generation",
                "Image quality",
                "Image size",
                "Image format",
                "Image prompt enhancement",
                "Illustrations in documents",
                "Animations in presentations",
                "Exchange rhythm",
                "Always ask before an MCP tool",
                "Full name",
                "Profile picture",
                "Light mode starts",
                "Absolute black starts",
            ),
            strict=True,
        )
    ),
    "fr": dict(
        zip(
            _APPLICATION_FIELD_NAMES,
            (
                "Fuseau horaire",
                "Langue",
                "Personnalité",
                "Thème",
                "Couleur du thème",
                "Style des icônes",
                "Police",
                "Taille de police (px)",
                "Génération d’images",
                "Qualité d’image",
                "Taille d’image",
                "Format d’image",
                "Amélioration du prompt d’image",
                "Illustrations des documents",
                "Animations des présentations",
                "Rythme des échanges",
                "Toujours demander avant un outil MCP",
                "Nom complet",
                "Photo de profil",
                "Début du mode clair",
                "Début du noir absolu",
            ),
            strict=True,
        )
    ),
    "de": dict(
        zip(
            _APPLICATION_FIELD_NAMES,
            (
                "Zeitzone",
                "Sprache",
                "Persönlichkeit",
                "Design",
                "Designfarbe",
                "Symbolstil",
                "Schrift",
                "Schriftgröße (px)",
                "Bilderzeugung",
                "Bildqualität",
                "Bildgröße",
                "Bildformat",
                "Bildprompt-Verbesserung",
                "Illustrationen in Dokumenten",
                "Animationen in Präsentationen",
                "Gesprächsrhythmus",
                "Vor einem MCP-Werkzeug immer fragen",
                "Vollständiger Name",
                "Profilbild",
                "Heller Modus beginnt",
                "Absolutes Schwarz beginnt",
            ),
            strict=True,
        )
    ),
    "es": dict(
        zip(
            _APPLICATION_FIELD_NAMES,
            (
                "Zona horaria",
                "Idioma",
                "Personalidad",
                "Tema",
                "Color del tema",
                "Estilo de iconos",
                "Fuente",
                "Tamaño de fuente (px)",
                "Generación de imágenes",
                "Calidad de imagen",
                "Tamaño de imagen",
                "Formato de imagen",
                "Mejora del prompt de imagen",
                "Ilustraciones de los documentos",
                "Animaciones de las presentaciones",
                "Ritmo de conversación",
                "Preguntar siempre antes de una herramienta MCP",
                "Nombre completo",
                "Foto de perfil",
                "Inicio del modo claro",
                "Inicio del negro absoluto",
            ),
            strict=True,
        )
    ),
    "it": dict(
        zip(
            _APPLICATION_FIELD_NAMES,
            (
                "Fuso orario",
                "Lingua",
                "Personalità",
                "Tema",
                "Colore del tema",
                "Stile delle icone",
                "Carattere",
                "Dimensione del carattere (px)",
                "Generazione di immagini",
                "Qualità dell’immagine",
                "Dimensione dell’immagine",
                "Formato dell’immagine",
                "Miglioramento del prompt",
                "Illustrazioni dei documenti",
                "Animazioni delle presentazioni",
                "Ritmo della conversazione",
                "Chiedere sempre prima di uno strumento MCP",
                "Nome completo",
                "Foto del profilo",
                "Inizio della modalità chiara",
                "Inizio del nero assoluto",
            ),
            strict=True,
        )
    ),
    "zh-CN": dict(
        zip(
            _APPLICATION_FIELD_NAMES,
            (
                "时区",
                "语言",
                "个性",
                "主题",
                "主题颜色",
                "图标样式",
                "字体",
                "字号（像素）",
                "图像生成",
                "图像质量",
                "图像尺寸",
                "图像格式",
                "图像提示词优化",
                "文档插图",
                "演示文稿动画",
                "交流节奏",
                "使用 MCP 工具前始终询问",
                "全名",
                "头像",
                "浅色模式开始时间",
                "纯黑模式开始时间",
            ),
            strict=True,
        )
    ),
}

_ASSISTANT_FIELD_NAMES = (
    "memory_enabled",
    "health_metrics_agents_enabled",
    "execution_mode",
    "use_last_known_location",
    "voice_enabled",
    "voice_mode_enabled",
    "voice_stt_mode",
    "tokens_display_enabled",
    "login_notifications_enabled",
    "onboarding_completed",
    "debug_panel_enabled",
    "response_display_mode",
    "writing_style_enabled",
)
_ASSISTANT_FIELD_COPY: dict[Language, tuple[str, ...]] = {
    "en": (
        "Long-term memory",
        "Health data use",
        "Execution mode",
        "Saved location use",
        "Spoken responses",
        "Voice input",
        "Speech recognition mode",
        "Token display",
        "Login notifications",
        "Onboarding completed",
        "Debug panel",
        "Response display mode",
        "Writing style",
    ),
    "fr": (
        "Mémoire à long terme",
        "Utilisation des données de santé",
        "Mode d’exécution",
        "Utilisation de la position enregistrée",
        "Réponses vocales",
        "Saisie vocale",
        "Mode de reconnaissance vocale",
        "Affichage des tokens",
        "Notifications de connexion",
        "Parcours de bienvenue terminé",
        "Panneau de diagnostic",
        "Mode d’affichage des réponses",
        "Style d’écriture",
    ),
    "de": (
        "Langzeitgedächtnis",
        "Nutzung von Gesundheitsdaten",
        "Ausführungsmodus",
        "Nutzung des gespeicherten Standorts",
        "Gesprochene Antworten",
        "Spracheingabe",
        "Spracherkennungsmodus",
        "Token-Anzeige",
        "Anmeldebenachrichtigungen",
        "Einführung abgeschlossen",
        "Diagnosebereich",
        "Antwortanzeigemodus",
        "Schreibstil",
    ),
    "es": (
        "Memoria a largo plazo",
        "Uso de datos de salud",
        "Modo de ejecución",
        "Uso de ubicación guardada",
        "Respuestas habladas",
        "Entrada de voz",
        "Modo de reconocimiento de voz",
        "Visualización de tokens",
        "Notificaciones de inicio de sesión",
        "Bienvenida completada",
        "Panel de diagnóstico",
        "Modo de visualización de respuestas",
        "Estilo de escritura",
    ),
    "it": (
        "Memoria a lungo termine",
        "Uso dei dati sanitari",
        "Modalità di esecuzione",
        "Uso della posizione salvata",
        "Risposte vocali",
        "Input vocale",
        "Modalità di riconoscimento vocale",
        "Visualizzazione dei token",
        "Notifiche di accesso",
        "Introduzione completata",
        "Pannello diagnostico",
        "Modalità di visualizzazione delle risposte",
        "Stile di scrittura",
    ),
    "zh-CN": (
        "长期记忆",
        "健康数据使用",
        "执行模式",
        "已保存位置使用",
        "语音回复",
        "语音输入",
        "语音识别模式",
        "令牌显示",
        "登录通知",
        "引导已完成",
        "诊断面板",
        "回复显示模式",
        "写作风格",
    ),
}
for _language, _copy in _ASSISTANT_FIELD_COPY.items():
    APPLICATION_FIELD_LABELS[_language].update(zip(_ASSISTANT_FIELD_NAMES, _copy, strict=True))

APPLICATION_LOCATION_CLEAR: dict[Language, str] = {
    "en": "The saved location will be removed when this change is confirmed.",
    "fr": "La position enregistrée sera supprimée à la confirmation de cette modification.",
    "de": "Der gespeicherte Standort wird bei Bestätigung dieser Änderung entfernt.",
    "es": "La ubicación guardada se eliminará al confirmar este cambio.",
    "it": "La posizione salvata verrà rimossa alla conferma di questa modifica.",
    "zh-CN": "确认此更改后，将删除已保存的位置。",
}


class ApplicationFleetCopy(NamedTuple):
    note: str
    count_label: str
    current: str


class ApplicationRoutineCopy(NamedTuple):
    note: str
    title: str
    enabled: str
    disabled: str


APPLICATION_ROUTINE_RUN: dict[Language, ApplicationExportCopy] = {
    "fr": ApplicationExportCopy(
        "Demander un déclenchement manuel après confirmation et après ce tour de chat. Les conditions, l’approbation préalable, les questions en attente et les quotas restent appliqués. Des coûts LLM sont possibles. La demande enregistrée ne signifie pas que la routine a terminé : consultez son état et sa semaine pour le résultat. Une configuration modifiée avant le lancement sera refusée.",
        "Demande de lancement enregistrée ; consultez l’automatisation pour son résultat",
    ),
    "en": ApplicationExportCopy(
        "Request one manual trigger after confirmation and this chat turn. Conditions, prior approval, pending questions and quotas still apply. LLM costs may occur. A recorded request does not mean the routine finished: read its settings/week for the actual outcome. Configuration changes before launch are refused.",
        "Launch request recorded; check the routine for its result",
    ),
    "de": ApplicationExportCopy(
        "Eine manuelle Auslösung nach Bestätigung und diesem Chat-Turn anfordern. Bedingungen, vorherige Genehmigung, offene Fragen und Kontingente gelten weiterhin. LLM-Kosten sind möglich. Eine gespeicherte Anfrage bedeutet keinen abgeschlossenen Lauf: Einstellungen/Woche zeigen das Ergebnis. Änderungen vor dem Start werden abgelehnt.",
        "Startanfrage gespeichert; das Ergebnis finden Sie bei der Routine",
    ),
    "es": ApplicationExportCopy(
        "Solicitar una activación manual tras confirmar y finalizar este turno. Se mantienen condiciones, aprobación previa, preguntas pendientes y cuotas. Puede generar costes LLM. La solicitud guardada no significa que la rutina terminó: consulta sus ajustes y semana para el resultado. Se rechazan cambios de configuración antes de iniciar.",
        "Solicitud de inicio guardada; consulta la automatización para su resultado",
    ),
    "it": ApplicationExportCopy(
        "Richiedere un’attivazione manuale dopo la conferma e questo turno. Condizioni, approvazione preventiva, domande in sospeso e quote restano applicate. Sono possibili costi LLM. La richiesta salvata non indica che l’automazione è terminata: consultare impostazioni/settimana per il risultato. Modifiche prima dell’avvio vengono rifiutate.",
        "Richiesta di avvio salvata; consultare l’automazione per il risultato",
    ),
    "zh-CN": ApplicationExportCopy(
        "确认并结束本轮聊天后请求一次手动触发。条件、事先审批、待答问题及配额仍然适用，可能产生 LLM 费用。请求已保存不代表任务已完成，请查看设置和本周记录获取结果。启动前的配置变更将被拒绝。",
        "启动请求已保存，请查看自动任务的结果",
    ),
}
