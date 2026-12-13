"""Localized strings for a personal MCP server's contract-change notification (6 languages).

Data module (SLOC-cap exempt family, core/i18n_*). Backend-canonical language codes:
``zh-CN`` for Chinese; every raw variant routes through ``resolve_language`` — never an
ad-hoc ``language[:2]``. A server's name is the person's own label and is never
translated. Counts are written as « label: number », which needs no plural form in any
of the six languages.
"""

from __future__ import annotations

from collections.abc import Sequence

from src.core.i18n import resolve_language

#: ``body`` interpolates {servers} (the names, joined) and {url} (the settings section);
#: ``line`` interpolates {name} and {details}; each part interpolates {count}. A server's
#: parts are joined by ``separator``, two servers by ``between``.
MCP_CONTRACT_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title": "An MCP server changed its tools",
        "body": (
            "What these MCP servers offer has changed: {servers}. "
            "Check their tools in Settings › MCP servers: {url}"
        ),
        "line": "{name} ({details})",
        "added": "added: {count}",
        "removed": "removed: {count}",
        "changed": "changed: {count}",
        "separator": ", ",
        "between": "; ",
    },
    "fr": {
        "title": "Un serveur MCP a changé ses outils",
        "body": (
            "Ce que proposent ces serveurs MCP a changé : {servers}. "
            "Vérifie leurs outils dans Réglages › Serveurs MCP : {url}"
        ),
        "line": "{name} ({details})",
        "added": "ajoutés : {count}",
        "removed": "retirés : {count}",
        "changed": "modifiés : {count}",
        "separator": ", ",
        "between": "; ",
    },
    "de": {
        "title": "Ein MCP-Server hat seine Werkzeuge geändert",
        "body": (
            "Das Angebot dieser MCP-Server hat sich geändert: {servers}. "
            "Prüfe ihre Werkzeuge unter Einstellungen › MCP-Server: {url}"
        ),
        "line": "{name} ({details})",
        "added": "hinzugefügt: {count}",
        "removed": "entfernt: {count}",
        "changed": "geändert: {count}",
        "separator": ", ",
        "between": "; ",
    },
    "es": {
        "title": "Un servidor MCP ha cambiado sus herramientas",
        "body": (
            "Lo que ofrecen estos servidores MCP ha cambiado: {servers}. "
            "Revisa sus herramientas en Ajustes › Servidores MCP: {url}"
        ),
        "line": "{name} ({details})",
        "added": "añadidas: {count}",
        "removed": "retiradas: {count}",
        "changed": "modificadas: {count}",
        "separator": ", ",
        "between": "; ",
    },
    "it": {
        "title": "Un server MCP ha cambiato i suoi strumenti",
        "body": (
            "Quello che offrono questi server MCP è cambiato: {servers}. "
            "Controlla i loro strumenti in Impostazioni › Server MCP: {url}"
        ),
        "line": "{name} ({details})",
        "added": "aggiunti: {count}",
        "removed": "rimossi: {count}",
        "changed": "modificati: {count}",
        "separator": ", ",
        "between": "; ",
    },
    "zh-CN": {
        "title": "有 MCP 服务器更改了它的工具",
        "body": "这些 MCP 服务器提供的内容已更改：{servers}。请在“设置 › MCP 服务器”中查看它们的工具：{url}",
        "line": "{name}（{details}）",
        "added": "新增：{count}",
        "removed": "移除：{count}",
        "changed": "修改：{count}",
        "separator": "，",
        "between": "；",
    },
}


def get_mcp_contract_notification(
    language: str | None, servers: Sequence[tuple[str, int, int, int]], url: str
) -> tuple[str, str]:
    """Localized (title, body) naming every server whose contract changed.

    Args:
        language: Raw user language (any variant; the declared one when absent).
        servers: Each server's (name, added, removed, changed) counts.
        url: The settings section the person checks the tools in.

    Returns:
        (notification_title, notification_body) in the person's language.
    """
    strings = MCP_CONTRACT_STRINGS.get(resolve_language(language), MCP_CONTRACT_STRINGS["en"])
    lines = []
    for name, added, removed, changed in servers:
        parts = [
            strings[key].format(count=count)
            for key, count in (("added", added), ("removed", removed), ("changed", changed))
            if count
        ]
        lines.append(strings["line"].format(name=name, details=strings["separator"].join(parts)))
    body = strings["body"].format(servers=strings["between"].join(lines), url=url)
    return strings["title"], body
