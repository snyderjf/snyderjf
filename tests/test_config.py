"""Tests for environment-driven configuration loading."""

from __future__ import annotations

import json

import pytest

from monday_crm.config import ConfigError, load_config


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for key in (
        "MONDAY_API_TOKEN", "MONDAY_BOARD_ID", "MONDAY_COLUMN_MAP",
        "MONDAY_COLUMN_MAP_FILE", "MONDAY_DEFAULT_GROUP_ID",
        "MONDAY_MATCH_CASE_INSENSITIVE",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MONDAY_API_TOKEN", "t")
    monkeypatch.setenv("MONDAY_BOARD_ID", "42")


def test_minimal_config_loads():
    config = load_config()
    assert config.board_id == 42
    assert config.column_map == {}
    assert config.match_case_insensitive is True


def test_non_integer_board_id_raises(monkeypatch):
    monkeypatch.setenv("MONDAY_BOARD_ID", "not-a-number")
    with pytest.raises(ConfigError):
        load_config()


def test_inline_column_map_parsed(monkeypatch):
    monkeypatch.setenv("MONDAY_COLUMN_MAP", json.dumps({"firm": "text"}))
    assert load_config().column_map == {"firm": "text"}


def test_column_map_file_loaded(monkeypatch, tmp_path):
    path = tmp_path / "map.json"
    path.write_text(json.dumps({"status": "status1"}))
    monkeypatch.setenv("MONDAY_COLUMN_MAP_FILE", str(path))
    assert load_config().column_map == {"status": "status1"}


def test_inline_column_map_takes_precedence_over_file(monkeypatch, tmp_path):
    path = tmp_path / "map.json"
    path.write_text(json.dumps({"status": "from_file"}))
    monkeypatch.setenv("MONDAY_COLUMN_MAP_FILE", str(path))
    monkeypatch.setenv("MONDAY_COLUMN_MAP", json.dumps({"status": "inline"}))
    assert load_config().column_map == {"status": "inline"}


def test_invalid_column_map_json_raises(monkeypatch):
    monkeypatch.setenv("MONDAY_COLUMN_MAP", "{not json")
    with pytest.raises(ConfigError):
        load_config()


def test_column_map_must_be_string_to_string(monkeypatch):
    monkeypatch.setenv("MONDAY_COLUMN_MAP", json.dumps({"firm": 123}))
    with pytest.raises(ConfigError):
        load_config()


def test_comment_key_in_map_is_rejected_unless_string(monkeypatch):
    # The example file uses a string "_comment", which is allowed (string->string).
    monkeypatch.setenv("MONDAY_COLUMN_MAP", json.dumps({"_comment": "note", "firm": "text"}))
    assert load_config().column_map == {"_comment": "note", "firm": "text"}
