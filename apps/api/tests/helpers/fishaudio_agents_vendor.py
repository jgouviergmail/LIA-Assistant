"""The Fish Audio Agents API as a stateful ``httpx.MockTransport`` handler.

Every answer reproduces what the real API returned on 2026-11-18 (the owner's
test workspace, a throwaway agent): the shapes, the status codes, and the rules
a client can trip on —

- a session runs the last PUBLISHED version; a never-published agent answers
  409 ``Agent has no published version``;
- ``POST …/publish`` with a ``config`` patches the draft AND publishes it; with
  nothing changed it answers 200 ``created: false``; a stale
  ``expected_config_hash`` answers 409 ``reason: draft_changed``; an unknown
  tool id answers 422;
- ``PATCH /agents/{id}`` REPLACES ``overrides_allowed`` at once, versions untouched;
- tools: two tools may share a name, a listing row is a summary (no
  ``parameters``), ``PATCH`` merges and refuses ``tool_type``, a blocking tool
  above 120 s is refused, a delete while a draft names the tool answers 409;
- a field the API does not know answers 422 with a LIST of errors.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any

import httpx

from src.core.constants import FISHAUDIO_AGENTS_LIVEKIT_HOST

BASE_PATH = "/v1/agent"
#: The voice library lives beside the agents API, on the same host and key.
LIBRARY_PATH = "/model"
ALL_OVERRIDES = [
    "first_message",
    "system_prompt",
    "voice_id",
    "language",
    "asr.model",
    "llm.fallback",
]
CLIENT_TOOL_NAME = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]{0,63}$")
#: What the workspace adds to every tool it is sent: its own defaults.
TOOL_DEFAULTS: dict[str, Any] = {
    "method": "POST",
    "url": "",
    "content_type": "application/json",
    "body_template": "",
    "headers": [],
    "error_handling": "passthrough",
    "mock_responses": [],
    "execution_mode": "blocking",
    "pre_tool_speech": {"mode": "auto", "message": ""},
}


def default_config() -> dict[str, Any]:
    """A draft as the console creates it (the owner's own agent, abridged)."""
    return {
        "prompt": {
            "system_prompt": "",
            "first_message_mode": "prompt",
            "first_message": "Hi! Thanks for calling.",
            "first_message_prompt": "Greet the caller and ask what you can help with.",
        },
        "voice": {
            "voice_id": "clara",
            "speaking_language": "fr",
            "tts_model": "drama-3",
            "engine": "live3",
            "live3_voice": "Clara",
        },
        "conversation": {"max_duration_seconds": 1800, "record_audio": True},
        "tools": {
            "enabled": True,
            "tool_ids": [],
            "system_tools": {"hang_up_call": True},
        },
        "llm": {"model": "openai/gpt-6.1-terra-fast", "custom": None},
    }


def config_hash(config: dict[str, Any]) -> str:
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def merge(target: dict[str, Any], patch: dict[str, Any]) -> None:
    """A config patch as the vendor applies it: deep-merged, a list replaced whole."""
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge(target[key], value)
        else:
            target[key] = copy.deepcopy(value)


def _error(status: int, message: str, **extra: Any) -> httpx.Response:
    return httpx.Response(status, json={"status": status, "message": message, **extra})


def _extra_forbidden(field: str) -> httpx.Response:
    return httpx.Response(
        422,
        json=[{"type": "extra_forbidden", "loc": [field], "msg": "Extra inputs are not permitted"}],
    )


class FishAudioVendor:
    """The agents API, in memory; every call recorded as ``(method, path, body)``."""

    def __init__(self, *, api_key: str = "sk-fish-test") -> None:
        self.api_key = api_key
        self.calls: list[tuple[str, str, Any]] = []
        self.agents: dict[str, dict[str, Any]] = {}
        self.tools: dict[str, dict[str, Any]] = {}
        self.sessions: dict[str, dict[str, Any]] = {}
        #: The voice library (``GET /model``), by voice id.
        self.voices: dict[str, dict[str, Any]] = {}
        #: The workspace's phone numbers, as the listing serves them.
        self.phone_numbers: list[dict[str, Any]] = []
        #: The dials already placed, by idempotency key: ``(body, session id)``.
        self.dials: dict[str, tuple[dict[str, Any], str]] = {}
        #: Answer an accepted dial without naming its session.
        self.nameless_dials = False
        #: Status to answer the NEXT matching ``(method, path suffix)`` with, once.
        self.refusals: dict[tuple[str, str], int] = {}
        #: Raise this transport error on the next matching ``(method, path suffix)``.
        self.transport_failures: dict[tuple[str, str], type[httpx.TransportError]] = {}
        self._tool_seq = 0
        #: Each tool's `updated_at`, moved by every write (measured 2026-12-17).
        self.tool_stamps: dict[str, str] = {}
        self._stamp_seq = 0
        self._session_seq = 0
        self._agent_seq = 0
        self.page_size_cap = 100

    # -- seeding ----------------------------------------------------------------------

    def add_agent(
        self,
        agent_id: str,
        *,
        name: str = "Agent",
        published: bool = True,
        overrides_allowed: list[str] | None = None,
        config: dict[str, Any] | None = None,
        status: str = "active",
        description: str = "",
    ) -> dict[str, Any]:
        draft = config if config is not None else default_config()
        agent = {
            "agent_id": agent_id,
            "name": name,
            "description": description,
            "status": status,
            "overrides_allowed": list(
                ALL_OVERRIDES if overrides_allowed is None else overrides_allowed
            ),
            "draft": copy.deepcopy(draft),
            "versions": [],
        }
        self.agents[agent_id] = agent
        if published:
            self._publish(agent, title=None)
        return agent

    def add_phone_number(
        self,
        number_id: str,
        phone_number: str,
        *,
        provider: str = "twilio",
        status: str = "active",
        supports_outbound: bool = True,
    ) -> dict[str, Any]:
        row = {
            "phone_number_id": number_id,
            "phone_number": phone_number,
            "provider": provider,
            "label": "",
            "agent_id": None,
            "status": status,
            "supports_outbound": supports_outbound,
        }
        self.phone_numbers.append(row)
        return row

    def add_voice(
        self,
        voice_id: str,
        *,
        languages: tuple[str, ...],
        tags: tuple[str, ...] = (),
        author_id: str = "a" * 32,
        task_count: int = 0,
        state: str = "trained",
        taken_down: bool = False,
    ) -> dict[str, Any]:
        """A voice model of the library, as ``GET /model`` serves one (measured 2026-11-25)."""
        voice = {
            "_id": voice_id,
            "type": "tts",
            "title": voice_id,
            "state": state,
            "languages": list(languages),
            "tags": list(tags),
            "visibility": "public",
            "dmca_taken_down": taken_down,
            "task_count": task_count,
            "author": {"_id": author_id, "nickname": "author"},
        }
        self.voices[voice_id] = voice
        return voice

    def add_tool(self, body: dict[str, Any], *, tool_id: str | None = None) -> str:
        self._tool_seq += 1
        new_id = tool_id or f"tool{self._tool_seq:04d}"
        self.tools[new_id] = {**copy.deepcopy(TOOL_DEFAULTS), **copy.deepcopy(body)}
        self.touch_tool(new_id)
        return new_id

    def touch_tool(self, tool_id: str) -> None:
        """Move a tool's stamp, as any write does on the vendor (an identical one too)."""
        self._stamp_seq += 1
        self.tool_stamps[tool_id] = f"2026-12-17T00:00:{self._stamp_seq:02d}.000000Z"

    def live_config(self, agent_id: str) -> dict[str, Any]:
        """The config of the version sessions run today."""
        config: dict[str, Any] = self.agents[agent_id]["versions"][-1]["config"]
        return config

    def _publish(self, agent: dict[str, Any], *, title: str | None) -> dict[str, Any]:
        version = {
            "version_number": len(agent["versions"]) + 1,
            "version_title": title,
            "version_description": None,
            "config_hash": config_hash(agent["draft"]),
            "published_at": "2026-11-18T00:00:00Z",
            "config": copy.deepcopy(agent["draft"]),
        }
        agent["versions"].append(version)
        return version

    def paths(self, method: str) -> list[str]:
        return [path for called, path, _body in self.calls if called == method]

    # -- the transport ----------------------------------------------------------------

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        path = request.url.path
        self.calls.append((request.method, path, body))
        for (method, suffix), failure in list(self.transport_failures.items()):
            if request.method == method and path.endswith(suffix):
                del self.transport_failures[(method, suffix)]
                raise failure("vendor unreachable", request=request)
        if request.headers.get("authorization") != f"Bearer {self.api_key}":
            return _error(401, "Invalid token")
        for (method, suffix), status in list(self.refusals.items()):
            if request.method == method and path.endswith(suffix):
                del self.refusals[(method, suffix)]
                return _error(status, "refused by the test")
        if path == LIBRARY_PATH or path.startswith(f"{LIBRARY_PATH}/"):
            return self._library(request)
        if not path.startswith(BASE_PATH):
            return _error(404, "Not found")
        parts = path[len(BASE_PATH) :].strip("/").split("/")
        handler = getattr(self, f"_{parts[0].replace('-', '_')}", None)
        if handler is None:
            return _error(404, "Not found")
        answer: httpx.Response = handler(request, parts[1:], body)
        return answer

    # -- the voice library ------------------------------------------------------------

    def _library(self, request: httpx.Request) -> httpx.Response:
        """``GET /model`` (filtered, most used first) and ``GET /model/{id}``.

        The filters the real listing applied on 2026-11-25: ``author_id``,
        ``language`` and ``tag`` each narrow it, ``sort_by=task_count`` orders it.
        ``tag`` may be given several times: a voice then carries every one of
        them (measured the same day: a region and a gender).
        """
        voice_id = request.url.path[len(LIBRARY_PATH) :].strip("/")
        if voice_id:
            voice = self.voices.get(voice_id)
            return (
                httpx.Response(200, json=copy.deepcopy(voice))
                if voice is not None
                else _error(404, "Model not found")
            )
        params = request.url.params
        rows = [
            voice
            for voice in self.voices.values()
            if ("author_id" not in params or voice["author"]["_id"] == params["author_id"])
            and ("language" not in params or params["language"] in voice["languages"])
            and set(params.get_list("tag")) <= set(voice["tags"])
        ]
        rows.sort(key=lambda voice: -int(voice["task_count"]))
        size = min(int(params.get("page_size", "10")), self.page_size_cap)
        return httpx.Response(
            200,
            json={
                "total": len(rows),
                "items": copy.deepcopy(rows[:size]),
                "has_more": len(rows) > size,
            },
        )

    def _page(self, request: httpx.Request, rows: list[dict[str, Any]], key: str) -> httpx.Response:
        size = min(int(request.url.params.get("page_size", "30")), self.page_size_cap)
        start = int(request.url.params.get("cursor", "0"))
        page = rows[start : start + size]
        more = start + size < len(rows)
        return httpx.Response(
            200,
            json={
                key: page,
                "has_more": more,
                "next_cursor": str(start + size) if more else None,
                "total": None,
            },
        )

    # -- agents -----------------------------------------------------------------------

    def _agent_entity(self, agent: dict[str, Any]) -> dict[str, Any]:
        return {
            "agent_id": agent["agent_id"],
            "name": agent["name"],
            "description": agent.get("description", ""),
            "status": agent["status"],
            "publication_state": "live" if agent["versions"] else "draft",
            "overrides_allowed": list(agent["overrides_allowed"]),
        }

    def _create_agent(self, body: dict[str, Any]) -> httpx.Response:
        for field in body:
            if field not in {"name", "description", "config"}:
                return _extra_forbidden(field)
        if not isinstance(body.get("name"), str) or not body["name"]:
            return httpx.Response(
                422, json=[{"type": "missing", "loc": ["name"], "msg": "Field required"}]
            )
        self._agent_seq += 1
        # Measured 2026-11-18: an agent the API creates is a DRAFT, its
        # configuration LIA's atop the platform defaults, every override allowed.
        draft = default_config()
        merge(draft, copy.deepcopy(body.get("config") or {}))
        agent = self.add_agent(
            f"agent{self._agent_seq:04d}",
            name=body["name"],
            published=False,
            config=draft,
            description=str(body.get("description") or ""),
        )
        return httpx.Response(201, json=self._agent_entity(agent))

    def _agents(self, request: httpx.Request, rest: list[str], body: Any) -> httpx.Response:
        if not rest and request.method == "POST":
            return self._create_agent(body or {})
        if not rest:
            rows = [self._agent_entity(a) for a in self.agents.values() if a["status"] == "active"]
            return self._page(request, rows, "agents")
        agent = self.agents.get(rest[0])
        if agent is None:
            return _error(404, "Agent not found")
        if len(rest) == 1:
            return self._agent(request, agent, body)
        if rest[1] == "config" and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "agent_id": agent["agent_id"],
                    "config_hash": config_hash(agent["draft"]),
                    **copy.deepcopy(agent["draft"]),
                },
            )
        if rest[1] == "publish" and request.method == "POST":
            return self._publish_request(agent, body or {})
        if rest[1] == "versions":
            return self._versions(request, agent, rest[2:])
        return _error(404, "Not found")

    def _agent(self, request: httpx.Request, agent: dict[str, Any], body: Any) -> httpx.Response:
        if request.method == "DELETE":
            del self.agents[agent["agent_id"]]
            return httpx.Response(204)
        if request.method == "PATCH":
            for field in body or {}:
                if field not in {"name", "description", "status", "overrides_allowed"}:
                    return _extra_forbidden(field)
            if "overrides_allowed" in (body or {}):
                agent["overrides_allowed"] = list(body["overrides_allowed"])
            if "description" in (body or {}):
                agent["description"] = str(body["description"])
        return httpx.Response(200, json=self._agent_entity(agent))

    def _publish_request(self, agent: dict[str, Any], body: dict[str, Any]) -> httpx.Response:
        current = config_hash(agent["draft"])
        expected = body.get("expected_config_hash")
        if expected is not None and expected != current:
            return _error(
                409,
                "Draft does not match expected_config_hash; read the draft again before publishing",
                reason="draft_changed",
                config_hash=current,
            )
        patch = body.get("config") or {}
        unknown = [
            tool_id
            for tool_id in (patch.get("tools") or {}).get("tool_ids") or []
            if tool_id not in self.tools
        ]
        if unknown:
            return _error(422, f"Unknown tool_ids: {', '.join(unknown)}")
        merge(agent["draft"], patch)
        live = agent["versions"][-1] if agent["versions"] else None
        if live is not None and live["config_hash"] == config_hash(agent["draft"]):
            return httpx.Response(200, json={**_without_config(live), "created": False})
        version = self._publish(agent, title=body.get("version_title"))
        return httpx.Response(200, json={**_without_config(version), "created": True})

    def _versions(
        self, request: httpx.Request, agent: dict[str, Any], rest: list[str]
    ) -> httpx.Response:
        newest_first = list(reversed(agent["versions"]))
        if not rest:
            return self._page(request, [_without_config(v) for v in newest_first], "versions")
        found = next((v for v in newest_first if str(v["version_number"]) == rest[0]), None)
        if found is None:
            return _error(404, "Version not found")
        return httpx.Response(200, json=copy.deepcopy(found))

    # -- tools ------------------------------------------------------------------------

    def _used_by(self, tool_id: str) -> int:
        return sum(
            tool_id in ((agent["draft"].get("tools") or {}).get("tool_ids") or [])
            for agent in self.agents.values()
        )

    def _tool_entity(self, tool_id: str) -> dict[str, Any]:
        tool = copy.deepcopy(self.tools[tool_id])
        # Measured 2026-11-18 on a webhook tool: a header's value is write-only
        # unless it is a template — served back `null` beside `has_secret: true`.
        tool["headers"] = [
            (
                {**header, "has_secret": False}
                if "{{" in str(header.get("value") or "")
                else {**header, "value": None, "has_secret": True}
            )
            for header in tool.get("headers") or []
        ]
        return {
            "tool_id": tool_id,
            "used_by": self._used_by(tool_id),
            "updated_at": self.tool_stamps.get(tool_id),
            **tool,
        }

    @staticmethod
    def _tool_refusal(tool: dict[str, Any]) -> httpx.Response | None:
        blocking = tool.get("execution_mode", "blocking") != "background"
        if blocking and int(tool.get("timeout_seconds", 30)) > 120:
            return httpx.Response(
                422,
                json=[
                    {
                        "type": "value_error",
                        "loc": [],
                        "msg": 'timeout_seconds above 120 requires execution_mode "background"',
                    }
                ],
            )
        if tool.get("tool_type") == "client" and not CLIENT_TOOL_NAME.match(str(tool.get("name"))):
            return httpx.Response(
                422,
                json=[{"type": "value_error", "loc": [], "msg": "Client tool names must match"}],
            )
        return None

    def _tools(self, request: httpx.Request, rest: list[str], body: Any) -> httpx.Response:
        if not rest:
            if request.method == "POST":
                refusal = self._tool_refusal(body or {})
                if refusal is not None:
                    return refusal
                tool_id = self.add_tool(body or {})
                return httpx.Response(201, json=self._tool_entity(tool_id))
            rows = [
                {
                    "tool_id": tool_id,
                    "name": tool.get("name"),
                    "tool_type": tool.get("tool_type"),
                    "used_by": self._used_by(tool_id),
                    "updated_at": self.tool_stamps.get(tool_id),
                }
                for tool_id, tool in self.tools.items()
            ]
            return self._page(request, rows, "tools")
        tool_id = rest[0]
        if tool_id not in self.tools:
            return _error(404, "Tool not found")
        if request.method == "GET":
            return httpx.Response(200, json=self._tool_entity(tool_id))
        if request.method == "PATCH":
            if "tool_type" in (body or {}):
                return _extra_forbidden("tool_type")
            candidate = {**self.tools[tool_id], **(body or {})}
            refusal = self._tool_refusal(candidate)
            if refusal is not None:
                return refusal
            self.tools[tool_id] = candidate
            self.touch_tool(tool_id)
            return httpx.Response(200, json=self._tool_entity(tool_id))
        if request.method == "DELETE":
            used = self._used_by(tool_id)
            if used:
                return _error(409, f"Tool is attached to {used} agent(s); detach it first")
            del self.tools[tool_id]
            return httpx.Response(204)
        return _error(405, "Method not allowed")

    # -- sessions ---------------------------------------------------------------------

    _SESSION_FIELDS = frozenset(
        {
            "agent_id",
            "name",
            "overrides",
            "dynamic_variables",
            "tool_events",
            "end_user_id",
            "metadata",
            "llm_extra_body",
            "record_audio",
            "timezone",
            "client_timezone",
            "context",
        }
    )

    def _sessions(self, request: httpx.Request, rest: list[str], body: Any) -> httpx.Response:
        if not rest and request.method == "POST":
            return self._create_session(body or {})
        session = self.sessions.get(rest[0]) if rest else None
        if session is None:
            return _error(404, "Session not found")
        if len(rest) == 2 and rest[1] == "end" and request.method == "POST":
            session["status"] = "completed" if session["status"] == "active" else "failed"
            return httpx.Response(204)
        return httpx.Response(200, json=copy.deepcopy(session))

    def _create_session(self, body: dict[str, Any]) -> httpx.Response:
        for field in body:
            if field not in self._SESSION_FIELDS:
                return _extra_forbidden(field)
        agent = self.agents.get(str(body.get("agent_id")))
        if agent is None:
            return _error(404, "Agent not found")
        if not agent["versions"]:
            return _error(409, "Agent has no published version")
        refused = [
            field
            for field in (body.get("overrides") or {})
            if field not in agent["overrides_allowed"]
        ]
        if refused:
            return _error(400, f"Overrides not enabled for this agent: {', '.join(refused)}")
        self._session_seq += 1
        session_id = f"sess_{self._session_seq:04d}"
        self.sessions[session_id] = {
            "session_id": session_id,
            "agent_id": agent["agent_id"],
            "status": "pending",
            "end_reason": None,
            "duration_seconds": None,
            "items": [],
            "request": copy.deepcopy(body),
        }
        return httpx.Response(
            201,
            json={
                "session_id": session_id,
                "expires_at": "2099-01-01T00:05:00Z",
                "max_duration_seconds": 1800,
                "transport": "livekit",
                "livekit_url": f"wss://{FISHAUDIO_AGENTS_LIVEKIT_HOST}",
                "token": f"jwt-{session_id}",
            },
        )

    # -- telephony --------------------------------------------------------------------

    def _phone_numbers(self, request: httpx.Request, rest: list[str], body: Any) -> httpx.Response:
        if rest or request.method != "GET":
            return _error(404, "Not found")
        return self._page(request, copy.deepcopy(self.phone_numbers), "phone_numbers")

    _PHONE_CALL_FIELDS = frozenset(
        {
            "agent_id",
            "phone_number_id",
            "to_number",
            "dynamic_variables",
            "overrides",
            "metadata",
            "llm_extra_body",
            "sip_headers",
        }
    )

    def _phone_calls(self, request: httpx.Request, rest: list[str], body: Any) -> httpx.Response:
        """An outbound dial, refused as the vendor refuses one (measured 2026-11-18, no call placed)."""
        if rest or request.method != "POST":
            return _error(404, "Not found")
        body = body or {}
        for field in body:
            if field not in self._PHONE_CALL_FIELDS:
                return _extra_forbidden(field)
        key = request.headers.get("idempotency-key")
        if key is not None and key in self.dials:
            placed, session_id = self.dials[key]
            if placed != body:
                return _error(422, "Idempotency-Key reused", reason="idempotency_key_reuse")
            return httpx.Response(201, json={"session_id": session_id, "status": "queued"})
        number = next(
            (
                row
                for row in self.phone_numbers
                if row["phone_number_id"] == body.get("phone_number_id")
            ),
            None,
        )
        if number is None:
            return _error(404, "Phone number not found", reason="number_not_found")
        agent = self.agents.get(str(body.get("agent_id")))
        if agent is None:
            return _error(404, "Agent not found", reason="agent_not_found")
        if not agent["versions"]:
            return _error(409, "Agent has no published version", reason="agent_not_published")
        if not number["supports_outbound"]:
            return _error(422, "Number cannot place calls", reason="number_termination_missing")
        refused = [
            field
            for field in (body.get("overrides") or {})
            if field not in agent["overrides_allowed"]
        ]
        if refused:
            return _error(400, f"Overrides not enabled for this agent: {', '.join(refused)}")
        self._session_seq += 1
        session_id = f"sess_{self._session_seq:04d}"
        self.sessions[session_id] = {
            "session_id": session_id,
            "agent_id": agent["agent_id"],
            "status": "pending",
            "direction": "outbound",
            "dial_status": None,
            "end_reason": None,
            "duration_seconds": None,
            "metadata": copy.deepcopy(body.get("metadata")),
            "items": [],
            "request": copy.deepcopy(body),
        }
        if key is not None:
            self.dials[key] = (copy.deepcopy(body), session_id)
        if self.nameless_dials:
            # Accepted and placed, but the answer names no session (never seen;
            # the shape an accepted dial must still survive).
            return httpx.Response(201, json={"status": "queued"})
        return httpx.Response(201, json={"session_id": session_id, "status": "queued"})


def _without_config(version: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in version.items() if key != "config"}


__all__ = ["ALL_OVERRIDES", "FishAudioVendor", "config_hash", "default_config", "merge"]
