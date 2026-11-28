"""Optional Media setup: the TMDB key stays private, injection-safe, asked only with Media, resumable."""

import dataclasses
from pathlib import Path

import pytest

from scripts.install import envgen
from scripts.install.__main__ import run_install
from scripts.install.answers import InstallInputError, _media_settings
from scripts.install.media import validate_media_settings
from scripts.install.run_context import EXIT_OK
from scripts.install.tests.flow_fakes import ANSWERS, _answers_file, _bundle, _deps, _IO, _Runner
from scripts.install.tests.test_answers import BASE_PUBLIC, SECRETS, _collect, _ScriptedIO

TMDB_KEY = "0123456789abcdef0123456789abcdef"  # gitleaks:allow


def test_the_tmdb_key_is_asked_only_when_media_runs() -> None:
    io = _ScriptedIO(BASE_PUBLIC, {**SECRETS, "tmdb_api_key": TMDB_KEY})
    _, private = _collect(io)
    assert "tmdb_api_key" not in io.secret_served
    assert not private.media_settings


def test_the_tmdb_key_is_hidden_and_never_enters_public_installer_state() -> None:
    io = _ScriptedIO({**BASE_PUBLIC, "media": "yes"}, {**SECRETS, "tmdb_api_key": TMDB_KEY})
    public, private = _collect(io)
    assert public.media is True
    assert "tmdb_api_key" in io.secret_served and "tmdb_api_key" not in io.public_served
    assert private.media_settings == {"TMDB_API_KEY": TMDB_KEY}
    assert TMDB_KEY not in repr(private) and TMDB_KEY not in repr(dataclasses.asdict(public))
    assert TMDB_KEY not in "".join(io.printed)


def test_skipping_the_key_keeps_the_guide_alone() -> None:
    io = _ScriptedIO({**BASE_PUBLIC, "media": "yes"}, {**SECRETS, "tmdb_api_key": ""})
    public, private = _collect(io)
    assert public.media is True
    assert not private.media_settings


def test_a_malformed_key_is_asked_again_until_it_is_valid() -> None:
    io = _ScriptedIO({**BASE_PUBLIC, "media": "yes"}, {**SECRETS, "tmdb_api_key": TMDB_KEY})
    io.with_retry("tmdb_api_key", ["short", "has a space in it"])
    _, private = _collect(io)
    assert io.secret_served.count("tmdb_api_key") == 3
    assert private.media_settings == {"TMDB_API_KEY": TMDB_KEY}


def test_a_malformed_key_in_an_answers_file_fails_before_artifacts_are_written(
    tmp_path: Path,
) -> None:
    root = _bundle(tmp_path)
    answers = dict(ANSWERS, media="yes", tmdb_api_key="short")
    code = run_install(
        ["--non-interactive", "--answers", str(_answers_file(root, answers))],
        _deps(root, _IO(), _Runner()),
    )
    assert code != EXIT_OK
    assert not (root / ".env").exists()


def test_a_too_short_key_is_an_input_error() -> None:
    with pytest.raises(InstallInputError, match="invalid_media_configuration"):
        _media_settings({"tmdb_api_key": "x" * 8})


def test_an_unexpected_setting_name_is_refused() -> None:
    with pytest.raises(ValueError, match="incomplete_media_configuration"):
        validate_media_settings({"TMDB_TOKEN": TMDB_KEY})


@pytest.mark.parametrize("key", ["abc\nINJECTED=1", "has a space in it", "x" * 15])
def test_a_provided_key_cannot_inject_env_lines(tmp_path: Path, key: str) -> None:
    with pytest.raises(ValueError):
        envgen.media_environment(tmp_path / ".env", {"TMDB_API_KEY": key})


def test_skipping_the_key_preserves_the_operator_value(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text(f"TMDB_API_KEY={TMDB_KEY}\nOTHER_PRIVATE=preserve\n", encoding="utf-8")
    before = path.read_bytes()
    assert envgen.media_environment(path, {}) == {"TMDB_API_KEY": TMDB_KEY}
    assert path.read_bytes() == before


def test_complete_install_writes_the_key_only_to_private_env_not_state_or_logs(
    tmp_path: Path,
) -> None:
    root = _bundle(tmp_path)
    runner = _Runner()
    io = _IO()
    answers = dict(ANSWERS, media="yes", tmdb_api_key=TMDB_KEY)
    code = run_install(
        ["--non-interactive", "--answers", str(_answers_file(root, answers))],
        _deps(root, io, runner),
    )
    assert code == EXIT_OK
    env = (root / ".env").read_text("utf-8")
    assert f"TMDB_API_KEY={TMDB_KEY}" in env
    assert "MEDIA_ENABLED=true" in env
    for path in (root / ".install-state.json", root / "install.log"):
        assert TMDB_KEY not in path.read_text("utf-8")
    assert TMDB_KEY not in "".join(io.printed)
    assert all(TMDB_KEY not in str(call.get("stdin")) for call in runner.calls)
