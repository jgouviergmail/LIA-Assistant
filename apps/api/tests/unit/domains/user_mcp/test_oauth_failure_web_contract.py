"""The page words every reason the API can refuse an authorization for, and no other.

The API names a refusal by code (``user_mcp/authorization_errors``) and the web app turns
the code into a sentence (``apps/web/src/lib/mcp-oauth-failure.ts``). A reason the API
produces that the page does not know would fall back to the generic failure, in silence; a
reason the page knows that the API never produces is a translation nobody reads (ADR-303).
TypeScript types are erased at run time, so Python reads the declaration as SOURCE; a
frontend test holds each reason worded in the six languages.

The answer of a server is hand-written on both sides too: the card reads the redirections
the API serves under the same names.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.domains.user_mcp.authorization_errors import UNEXPECTED_CODE, refusal_code
from src.domains.user_mcp.schemas import MCPOAuthRedirectionResponse, UserMCPServerResponse
from src.infrastructure.mcp.oauth_failure import MCPOAuthFailure

pytestmark = pytest.mark.unit

_WEB = Path(__file__).resolve().parents[5] / "web" / "src"
_FAILURES = _WEB / "lib" / "mcp-oauth-failure.ts"
_SERVERS_HOOK = _WEB / "hooks" / "useUserMCPServers.ts"


def _fields(interface: str) -> set[str]:
    source = _SERVERS_HOOK.read_text(encoding="utf-8")
    match = re.search(rf"export interface {interface}\s*\{{(.*?)\n\}}", source, re.S)
    assert match, f"interface {interface} not found: update this contract test"
    return {m.group(1) for m in re.finditer(r"^\s{2}(\w+)\??:", match.group(1), re.M)}


def test_the_web_list_is_the_reasons_the_api_names() -> None:
    source = _FAILURES.read_text(encoding="utf-8")
    declared = re.search(r"export const MCP_OAUTH_FAILURES = \[([^\]]*)\] as const", source)
    assert declared is not None, "MCP_OAUTH_FAILURES moved: update this contract test"

    assert re.findall(r"'([a-z_]+)'", declared.group(1)) == [
        member.value for member in MCPOAuthFailure
    ]


def test_the_web_reads_the_codes_under_the_prefix_the_api_writes() -> None:
    source = _FAILURES.read_text(encoding="utf-8")
    declared = re.search(r"export const MCP_OAUTH_CODE_PREFIX = '([a-z_]+)'", source)
    assert declared is not None, "MCP_OAUTH_CODE_PREFIX moved: update this contract test"
    prefix = declared.group(1)

    assert all(refusal_code(member) == f"{prefix}{member.value}" for member in MCPOAuthFailure)
    # A failure the flow did not name stays under this door's prefix, and is no reason.
    assert UNEXPECTED_CODE.startswith(prefix)
    assert UNEXPECTED_CODE.removeprefix(prefix) not in {member.value for member in MCPOAuthFailure}


def test_the_card_reads_the_redirections_the_api_serves() -> None:
    assert _fields("MCPOAuthRedirection") == set(MCPOAuthRedirectionResponse.model_fields)
    assert "oauth_redirections" in _fields("UserMCPServer")
    assert "oauth_redirections" in UserMCPServerResponse.model_fields
