"""Answer collection contract (B11/B13).

- interactive: public answers via input_fn, secrets STRICTLY via getpass_fn;
- invalid email/domain/host/password values re-prompt (interactive) or fail
  with a stable code (non-interactive);
- non-interactive requires the answers file; a missing secret is a stable
  error, never a prompt;
- the POSIX answers file must be private (0o600 — group/world access is
  rejected);
- every exposure branch yields a coherent PublicAnswers;
- the optional Gemini key is asked through getpass and may be left empty —
  interactively or by leaving it out of the answers file;
- a reconfiguration offers the answers in force as defaults and never asks
  the administrator's identity or a secret.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from scripts.install.answers import (
    InstallInputError,
    ask_yes_no,
    collect_answers,
    collect_reconfiguration,
    is_valid_email,
    is_valid_host,
    load_answers_file,
)
from scripts.install.model import Exposure, InstallMode, IOAdapter
from scripts.install.questions import (
    build_env_changes_confirmation,
    build_questions,
    build_reconfiguration_questions,
)

ADMIN_PASSWORD = "Xx12!!abcdA9$Z"
BASE_PUBLIC = {
    "wizard_language": "en",
    "exposure": "lan",
    "server_host": "192.168.1.50",
    "admin_email": "admin@ops.tld",
    "admin_name": "Ops",
    "default_language": "fr",
    "observability": "no",
    "self_diagnostics": "no",
    "skill_sandbox": "no",
    "live_mode": "no",
    "personal_radio": "no",
    "speaking_avatar": "no",
    "world": "no",
    "writing": "no",
    "personal_growth": "no",
    "media": "no",
    "news": "no",
    "lia_mailbox": "no",
    "composio": "no",
    "external_access": "no",
    "web_search": "no",
    "ntfy_server": "no",
}
SECRETS = {
    "admin_password": ADMIN_PASSWORD,
    "provider_key_deepseek": "dk-secret",
    "provider_key_anthropic": "sk-secret",
    # The optional key, left empty at the prompt: skipped.
    "provider_key_gemini": "",
    "maps_browser_key": "",
    "maps_map_id": "",
    # Asked on a domain exposure only (ADR-364), left empty: skipped.
    "turnstile_site_key": "",
    "turnstile_secret_key": "",
}


class _ScriptedIO:
    """IOAdapter backed by per-key scripted answers; records which fn served."""

    def __init__(self, public: dict[str, str], secrets: dict[str, str]) -> None:
        self._public = dict(public)
        self._secrets = dict(secrets)
        self.public_served: list[str] = []
        self.secret_served: list[str] = []
        self.printed: list[str] = []
        self._retries: dict[str, list[str]] = {}

    def with_retry(self, key: str, bad_then_good: list[str]) -> "_ScriptedIO":
        self._retries[key] = list(bad_then_good)
        return self

    @staticmethod
    def _key_of(prompt: str) -> str:
        # Prompts carry the canonical answer key as a stable "[key] " prefix
        # (it doubles as the --answers file key for operators).
        assert prompt.startswith("["), f"prompt lacks its key prefix: {prompt!r}"
        return prompt[1:].split("]", 1)[0]

    def adapter(self) -> IOAdapter:
        def _input(prompt: str) -> str:
            key = self._key_of(prompt)
            self.public_served.append(key)
            if key in self._retries and self._retries[key]:
                return self._retries[key].pop(0)
            return self._public[key]

        def _getpass(prompt: str) -> str:
            key = self._key_of(prompt)
            self.secret_served.append(key)
            if key in self._retries and self._retries[key]:
                return self._retries[key].pop(0)
            return self._secrets[key]

        return IOAdapter(input_fn=_input, getpass_fn=_getpass, print_fn=self.printed.append)


def _collect(io: _ScriptedIO, **kwargs: object):
    return collect_answers(
        build_questions(),
        io=io.adapter(),
        non_interactive=bool(kwargs.pop("non_interactive", False)),
        answers_path=kwargs.pop("answers_path", None),  # type: ignore[arg-type]
        mode=InstallMode.LOCAL,
        manifest_path=None,
    )


@pytest.mark.parametrize(
    ("value", "valid"),
    [
        ("admin@ops.tld", True),
        ("admin@qualification.lia", True),
        # Special-use TLDs (RFC 2606/6761): the backend's EmailStr refuses
        # them at LOGIN, so an admin bootstrapped with one can never sign
        # in — the wizard must reject the address at question time
        # (v1.30.1 qualification: admin@smoke.invalid, 422 on every login).
        ("admin@smoke.invalid", False),
        ("admin@demo.example", False),
        ("admin@ci.test", False),
        ("admin@box.localhost", False),
        ("not-an-email", False),
    ],
)
def test_email_validator_rejects_special_use_tlds(value: str, valid: bool) -> None:
    assert is_valid_email(value) is valid


@pytest.mark.parametrize(
    ("value", "valid"),
    [
        ("192.168.1.50", True),
        ("lia-box.local", True),
        ("fd00::50", True),
        # A zoned address names an interface of THIS host: no browser opens it.
        ("fe80::1%eth0", False),
        ("bad host!", False),
    ],
)
def test_host_validator_accepts_what_a_browser_can_open(value: str, valid: bool) -> None:
    assert is_valid_host(value) is valid


@pytest.mark.parametrize("exposure", ["proxy", "caddy"])
def test_the_api_takes_a_name_of_its_own(exposure: str) -> None:
    # One proxy serves each name once: Caddy refuses to start on a name served twice.
    public_answers = {
        **BASE_PUBLIC,
        "exposure": exposure,
        "web_domain": "lia.example.org",
        "api_domain": "api.example.org",
        "caddy_email": "acme@example.org",
    }
    public_answers.pop("server_host")
    io = _ScriptedIO(public_answers, SECRETS).with_retry(
        "api_domain", ["LIA.Example.org", "api.example.org"]
    )
    public, _secrets = _collect(io)
    assert (public.web_domain, public.api_domain) == ("lia.example.org", "api.example.org")
    assert io.public_served.count("api_domain") == 2


def test_an_answers_file_giving_the_api_the_web_domain_is_refused(tmp_path: Path) -> None:
    values = {
        **BASE_PUBLIC,
        **SECRETS,
        "exposure": "proxy",
        "web_domain": "lia.example.org",
        "api_domain": "lia.example.org",
    }
    values.pop("server_host")
    path = _write_answers(tmp_path / "answers.env", values)
    with pytest.raises(InstallInputError) as excinfo:
        _collect(_ScriptedIO({}, {}), non_interactive=True, answers_path=path)
    assert str(excinfo.value) == "invalid_answer:api_domain"


def test_interactive_lan_flow_routes_secrets_through_getpass_only() -> None:
    io = _ScriptedIO(BASE_PUBLIC, SECRETS)
    public, secrets = _collect(io)
    assert public.exposure is Exposure.LAN
    assert public.server_host == "192.168.1.50"
    assert public.web_domain is None and public.api_domain is None
    assert secrets.admin_password == ADMIN_PASSWORD
    assert set(secrets.provider_keys) == {"anthropic", "deepseek"}
    assert set(io.secret_served) == {
        "admin_password",
        "provider_key_deepseek",
        "provider_key_anthropic",
        "provider_key_gemini",
        "maps_browser_key",
        "maps_map_id",
    }
    assert not set(io.secret_served) & set(io.public_served)


def test_a_given_gemini_key_joins_the_provider_keys() -> None:
    io = _ScriptedIO(BASE_PUBLIC, {**SECRETS, "provider_key_gemini": "gm-secret"})
    _public, secrets = _collect(io)
    assert secrets.provider_keys == {
        "deepseek": "dk-secret",
        "anthropic": "sk-secret",
        "gemini": "gm-secret",
    }


def test_an_answers_file_may_leave_the_optional_key_out(tmp_path: Path) -> None:
    without_gemini = {
        k: v for k, v in {**BASE_PUBLIC, **SECRETS}.items() if k != "provider_key_gemini"
    }
    answers = _write_answers(tmp_path / "answers.env", without_gemini)
    io = _ScriptedIO({}, {})
    _public, secrets = _collect(io, non_interactive=True, answers_path=answers)
    assert set(secrets.provider_keys) == {"anthropic", "deepseek"}


def test_a_reconfiguration_keeps_what_runs_when_every_answer_is_enter() -> None:
    io = _ScriptedIO(BASE_PUBLIC, SECRETS)
    current, _secrets = _collect(io)
    enter_everywhere = _ScriptedIO({key: "" for key in BASE_PUBLIC}, {})
    candidate = collect_reconfiguration(
        build_reconfiguration_questions(current), io=enter_everywhere.adapter(), current=current
    )
    assert candidate == current
    # Neither the administrator's identity nor any secret is asked again.
    assert enter_everywhere.secret_served == []
    assert not {"admin_email", "admin_name"} & set(enter_everywhere.public_served)


def test_a_reconfiguration_to_caddy_asks_what_the_new_exposure_needs() -> None:
    io = _ScriptedIO(BASE_PUBLIC, SECRETS)
    current, _secrets = _collect(io)
    answers = {key: "" for key in BASE_PUBLIC}
    answers.update(
        exposure="caddy",
        web_domain="lia.example.org",
        api_domain="api.example.org",
        caddy_email="ops@example.org",
        observability="yes",
    )
    scripted = _ScriptedIO(answers, {})
    candidate = collect_reconfiguration(
        build_reconfiguration_questions(current), io=scripted.adapter(), current=current
    )
    assert candidate.exposure is Exposure.CADDY
    assert candidate.server_host is None
    assert (candidate.web_domain, candidate.api_domain) == ("lia.example.org", "api.example.org")
    assert candidate.observability is True
    assert (candidate.admin_email, candidate.mode) == (current.admin_email, current.mode)


@pytest.mark.parametrize(("typed", "applied"), [("", False), ("no", False), ("yes", True)])
def test_the_env_changes_confirmation_applies_only_on_yes(typed: str, applied: bool) -> None:
    io = _ScriptedIO({"apply_env_changes": typed}, {})
    confirmed = ask_yes_no(build_env_changes_confirmation(), io=io.adapter(), language="fr")
    assert confirmed is applied
    assert io.public_served == ["apply_env_changes"] and io.secret_served == []


def test_speaking_avatar_opt_in_is_public_and_has_no_provider_key_question() -> None:
    io = _ScriptedIO({**BASE_PUBLIC, "speaking_avatar": "yes"}, SECRETS)
    public, secrets = _collect(io)
    assert public.speaking_avatar is True
    assert "speaking_avatar" in io.public_served
    assert set(secrets.provider_keys) == {"anthropic", "deepseek"}


def test_world_opt_in_survives_reconfiguration_without_a_provider_key() -> None:
    io = _ScriptedIO({**BASE_PUBLIC, "world": "yes"}, SECRETS)
    public, secrets = _collect(io)
    assert public.world is True
    assert "world" in io.public_served
    assert set(secrets.provider_keys) == {"anthropic", "deepseek"}
    scripted = _ScriptedIO({key: "" for key in BASE_PUBLIC}, {})
    candidate = collect_reconfiguration(
        build_reconfiguration_questions(public), io=scripted.adapter(), current=public
    )
    assert candidate.world is True


@pytest.mark.parametrize(
    ("exposure", "extra"),
    [
        ("proxy", {"web_domain": "lia.example.org", "api_domain": "api.example.org"}),
        (
            "caddy",
            {
                "web_domain": "lia.example.org",
                "api_domain": "api.example.org",
                "caddy_email": "acme@example.org",
            },
        ),
    ],
)
def test_domain_exposures_collect_domains_not_host(exposure: str, extra: dict[str, str]) -> None:
    public_answers = {**BASE_PUBLIC, "exposure": exposure, **extra}
    public_answers.pop("server_host")
    io = _ScriptedIO(public_answers, SECRETS)
    public, _secrets = _collect(io)
    assert public.exposure.value == exposure
    assert public.server_host is None
    assert public.web_domain == "lia.example.org"
    if exposure == "caddy":
        assert public.caddy_email == "acme@example.org"
    else:
        assert public.caddy_email is None


@pytest.mark.parametrize(
    ("key", "bad", "good"),
    [
        ("admin_email", "not-an-email", "admin@ops.tld"),
        ("server_host", "bad host!", "192.168.1.50"),
        ("admin_password", "weak", ADMIN_PASSWORD),
    ],
)
def test_interactive_invalid_values_reprompt(key: str, bad: str, good: str) -> None:
    io = _ScriptedIO(BASE_PUBLIC, SECRETS).with_retry(key, [bad, good])
    public, secrets = _collect(io)
    assert public.admin_email == "admin@ops.tld"
    assert secrets.admin_password == ADMIN_PASSWORD
    assert any("invalid" in line.lower() for line in io.printed)


def test_password_policy_mirrors_the_backend_shape() -> None:
    # 10+ chars, 2 uppers, 2 digits, 2 specials — backend stays the authority.
    io = _ScriptedIO(BASE_PUBLIC, SECRETS).with_retry(
        "admin_password", ["Alllowercase11!!x", "xx12!!abcdzz", ADMIN_PASSWORD]
    )
    _public, secrets = _collect(io)
    assert secrets.admin_password == ADMIN_PASSWORD


def _write_answers(path: Path, values: dict[str, str]) -> Path:
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    return path


def test_non_interactive_reads_the_answers_file_and_never_prompts(
    tmp_path: Path,
) -> None:
    answers = _write_answers(tmp_path / "answers.env", {**BASE_PUBLIC, **SECRETS})
    io = _ScriptedIO({}, {})
    public, secrets = _collect(io, non_interactive=True, answers_path=answers)
    assert public.admin_email == "admin@ops.tld"
    assert secrets.provider_keys["anthropic"] == "sk-secret"
    assert io.public_served == [] and io.secret_served == []


def test_non_interactive_missing_secret_is_a_stable_error(tmp_path: Path) -> None:
    incomplete = {**BASE_PUBLIC, **SECRETS}
    incomplete.pop("provider_key_deepseek")
    answers = _write_answers(tmp_path / "answers.env", incomplete)
    with pytest.raises(InstallInputError) as excinfo:
        _collect(_ScriptedIO({}, {}), non_interactive=True, answers_path=answers)
    assert str(excinfo.value) == "missing_answer:provider_key_deepseek"
    assert "dk-secret" not in str(excinfo.value)


def test_older_answers_file_keeps_speaking_avatar_disabled(tmp_path: Path) -> None:
    previous_answers = {**BASE_PUBLIC, **SECRETS}
    previous_answers.pop("speaking_avatar")
    path = _write_answers(tmp_path / "answers.env", previous_answers)
    public, _secrets = _collect(_ScriptedIO({}, {}), non_interactive=True, answers_path=path)
    assert public.speaking_avatar is False


def test_the_instance_web_search_is_offered_and_enter_turns_it_on() -> None:
    # On unless the operator refuses it (ADR-382): a person with no search key of
    # their own then finds web links, and a person's own Brave key still wins.
    io = _ScriptedIO({**BASE_PUBLIC, "web_search": ""}, SECRETS)
    public, _secrets = _collect(io)
    assert public.web_search is True
    assert "web_search" in io.public_served


def test_a_refused_web_search_survives_reconfiguration() -> None:
    public, _secrets = _collect(_ScriptedIO(BASE_PUBLIC, SECRETS))
    assert public.web_search is False
    scripted = _ScriptedIO({key: "" for key in BASE_PUBLIC}, {})
    candidate = collect_reconfiguration(
        build_reconfiguration_questions(public), io=scripted.adapter(), current=public
    )
    assert candidate.web_search is False


def test_an_answers_file_that_does_not_mention_web_search_gets_the_default(
    tmp_path: Path,
) -> None:
    previous_answers = {**BASE_PUBLIC, **SECRETS}
    previous_answers.pop("web_search")
    path = _write_answers(tmp_path / "answers.env", previous_answers)
    public, _secrets = _collect(_ScriptedIO({}, {}), non_interactive=True, answers_path=path)
    assert public.web_search is True


def test_the_ntfy_server_stays_off_on_enter_and_asks_nothing_more() -> None:
    # ADR-391: LIA ships its own ntfy server switched off; a person can still
    # subscribe through a public server such as ntfy.sh.
    io = _ScriptedIO({**BASE_PUBLIC, "ntfy_server": ""}, SECRETS)
    public, _secrets = _collect(io)
    assert public.ntfy_server is False
    assert (public.ntfy_domain, public.ntfy_ios_relay) == (None, False)
    assert "ntfy_server" in io.public_served
    assert not {"ntfy_domain", "ntfy_ios_relay"} & set(io.public_served)


def test_a_lan_ntfy_server_needs_no_domain_and_leaves_ntfy_sh_out_on_enter() -> None:
    io = _ScriptedIO({**BASE_PUBLIC, "ntfy_server": "yes", "ntfy_ios_relay": ""}, SECRETS)
    public, _secrets = _collect(io)
    assert public.ntfy_server is True
    assert public.ntfy_domain is None
    # The relay tells ntfy.sh when a notification leaves: the operator's choice.
    assert public.ntfy_ios_relay is False
    assert "ntfy_domain" not in io.public_served
    assert "ntfy_ios_relay" in io.public_served


@pytest.mark.parametrize("exposure", ["proxy", "caddy"])
def test_a_ntfy_server_reached_on_a_domain_takes_a_name_of_its_own(exposure: str) -> None:
    # One proxy serves every name: a name already served would be claimed twice.
    public_answers = {
        **BASE_PUBLIC,
        "exposure": exposure,
        "web_domain": "lia.example.org",
        "api_domain": "api.example.org",
        "caddy_email": "acme@example.org",
        "ntfy_server": "yes",
        "ntfy_ios_relay": "yes",
    }
    public_answers.pop("server_host")
    io = _ScriptedIO(public_answers, SECRETS).with_retry(
        "ntfy_domain", ["lia.example.org", "API.Example.org", "ntfy.example.org"]
    )
    public, _secrets = _collect(io)
    assert (public.ntfy_server, public.ntfy_domain) == (True, "ntfy.example.org")
    assert public.ntfy_ios_relay is True
    assert io.public_served.count("ntfy_domain") == 3


def test_an_answers_file_naming_a_served_domain_for_ntfy_is_refused(tmp_path: Path) -> None:
    values = {
        **BASE_PUBLIC,
        **SECRETS,
        "exposure": "proxy",
        "web_domain": "lia.example.org",
        "api_domain": "api.example.org",
        "ntfy_server": "yes",
        "ntfy_domain": "lia.example.org",
    }
    values.pop("server_host")
    path = _write_answers(tmp_path / "answers.env", values)
    with pytest.raises(InstallInputError) as excinfo:
        _collect(_ScriptedIO({}, {}), non_interactive=True, answers_path=path)
    assert str(excinfo.value) == "invalid_answer:ntfy_domain"


def test_an_answers_file_that_does_not_mention_ntfy_runs_no_server(tmp_path: Path) -> None:
    previous_answers = {**BASE_PUBLIC, **SECRETS}
    previous_answers.pop("ntfy_server")
    path = _write_answers(tmp_path / "answers.env", previous_answers)
    public, _secrets = _collect(_ScriptedIO({}, {}), non_interactive=True, answers_path=path)
    assert (public.ntfy_server, public.ntfy_domain, public.ntfy_ios_relay) == (False, None, False)


def test_a_reconfiguration_keeps_the_ntfy_server_and_asks_its_domain_off_the_lan() -> None:
    current, _secrets = _collect(
        _ScriptedIO({**BASE_PUBLIC, "ntfy_server": "yes", "ntfy_ios_relay": "yes"}, SECRETS)
    )
    enter = {key: "" for key in (*BASE_PUBLIC, "ntfy_ios_relay")}
    kept = collect_reconfiguration(
        build_reconfiguration_questions(current), io=_ScriptedIO(enter, {}).adapter(), current=current
    )
    assert kept == current
    moving = dict(
        enter,
        exposure="proxy",
        web_domain="lia.example.org",
        api_domain="api.example.org",
        ntfy_domain="ntfy.example.org",
    )
    moved = collect_reconfiguration(
        build_reconfiguration_questions(current), io=_ScriptedIO(moving, {}).adapter(), current=current
    )
    assert (moved.ntfy_server, moved.ntfy_domain, moved.ntfy_ios_relay) == (
        True,
        "ntfy.example.org",
        True,
    )


def test_older_answers_file_keeps_world_disabled(tmp_path: Path) -> None:
    previous_answers = {**BASE_PUBLIC, **SECRETS}
    previous_answers.pop("world")
    path = _write_answers(tmp_path / "answers.env", previous_answers)
    public, _secrets = _collect(_ScriptedIO({}, {}), non_interactive=True, answers_path=path)
    assert public.world is False


def test_non_interactive_requires_an_answers_path() -> None:
    with pytest.raises(InstallInputError) as excinfo:
        _collect(_ScriptedIO({}, {}), non_interactive=True, answers_path=None)
    assert str(excinfo.value) == "missing_answers_file"


def test_non_interactive_invalid_value_fails_instead_of_reprompting(
    tmp_path: Path,
) -> None:
    answers = _write_answers(
        tmp_path / "answers.env", {**BASE_PUBLIC, **SECRETS, "admin_email": "nope"}
    )
    with pytest.raises(InstallInputError) as excinfo:
        _collect(_ScriptedIO({}, {}), non_interactive=True, answers_path=answers)
    assert str(excinfo.value) == "invalid_answer:admin_email"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes only")
def test_answers_file_must_be_private_on_posix(tmp_path: Path) -> None:
    answers = _write_answers(tmp_path / "answers.env", {**BASE_PUBLIC, **SECRETS})
    answers.chmod(0o644)
    with pytest.raises(InstallInputError) as excinfo:
        load_answers_file(answers)
    assert str(excinfo.value) == "answers_file_not_private"


def test_load_answers_file_missing_path_is_stable(tmp_path: Path) -> None:
    with pytest.raises(InstallInputError) as excinfo:
        load_answers_file(tmp_path / "absent.env")
    assert str(excinfo.value) == "answers_file_missing"
