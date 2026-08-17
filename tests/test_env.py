from __future__ import annotations

import os
from pathlib import Path

from local_secretary.config import Settings
from local_secretary.env import load_dotenv


def test_load_dotenv_explicit_path_sets_variables(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ENV_TEST_FOO=bar\n# comment line\n", encoding="utf-8")
    assert "ENV_TEST_FOO" not in os.environ
    try:
        values = load_dotenv(env_file)
        assert values["ENV_TEST_FOO"] == "bar"
        assert os.environ["ENV_TEST_FOO"] == "bar"
    finally:
        os.environ.pop("ENV_TEST_FOO", None)


def test_existing_environment_wins_over_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ENV_TEST_FOO", "from-shell")
    env_file = tmp_path / ".env"
    env_file.write_text("ENV_TEST_FOO=from-file\n", encoding="utf-8")
    load_dotenv(env_file)
    assert os.environ["ENV_TEST_FOO"] == "from-shell"


def test_shell_export_beats_dotenv_in_settings(tmp_path: Path, monkeypatch) -> None:
    """LOCAL_SECRETARY_PROVIDER=fake uv run ... must win over .env's cloud."""
    env_file = tmp_path / ".env"
    env_file.write_text("LOCAL_SECRETARY_PROVIDER=cloud\n", encoding="utf-8")
    monkeypatch.setenv("LOCAL_SECRETARY_PROVIDER", "fake")
    monkeypatch.chdir(tmp_path)
    settings = Settings.load()
    assert settings.provider == "fake"


def test_missing_file_is_a_noop() -> None:
    assert load_dotenv("/nonexistent/.env") == {}


def test_quotes_export_and_inline_comments(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "export ENV_TEST_QUOTED=\"hello world\"\n"
        "ENV_TEST_PLAIN=value # trailing\n"
        "ENV_TEST_SINGLE='a b'\n",
        encoding="utf-8",
    )
    try:
        values = load_dotenv(env_file)
        assert values["ENV_TEST_QUOTED"] == "hello world"
        assert values["ENV_TEST_PLAIN"] == "value"
        assert values["ENV_TEST_SINGLE"] == "a b"
    finally:
        for key in ("ENV_TEST_QUOTED", "ENV_TEST_PLAIN", "ENV_TEST_SINGLE"):
            os.environ.pop(key, None)


def test_find_dotenv_walks_up_from_cwd(tmp_path: Path, monkeypatch) -> None:
    nested = tmp_path / "nested" / "deeper"
    nested.mkdir(parents=True)
    (tmp_path / ".env").write_text("ENV_TEST_DISCOVERED=discovered\n", encoding="utf-8")
    monkeypatch.chdir(nested)
    assert "ENV_TEST_DISCOVERED" not in os.environ
    try:
        values = load_dotenv()
        assert values["ENV_TEST_DISCOVERED"] == "discovered"
        assert os.environ["ENV_TEST_DISCOVERED"] == "discovered"
    finally:
        os.environ.pop("ENV_TEST_DISCOVERED", None)
