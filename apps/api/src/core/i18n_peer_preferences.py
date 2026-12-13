"""Consent confirmation names the two independent source audiences precisely."""

from src.core.i18n_types import Language

PEER_PREFERENCES_COPY: dict[Language, tuple[str, str]] = {
    "fr": (
        "Être trouvable par les autres utilisateurs",
        "Montrer mon adresse aux connexions acceptées",
    ),
    "en": (
        "Be discoverable by other users",
        "Show my address to accepted connections",
    ),
    "de": (
        "Für andere Nutzer auffindbar sein",
        "Meine Adresse akzeptierten Verbindungen zeigen",
    ),
    "es": (
        "Permitir que otros usuarios me encuentren",
        "Mostrar mi dirección a conexiones aceptadas",
    ),
    "it": (
        "Essere trovabile dagli altri utenti",
        "Mostrare il mio indirizzo alle connessioni accettate",
    ),
    "zh-CN": (
        "允许其他用户搜索到我",
        "向已接受的连接显示我的邮箱地址",
    ),
}
