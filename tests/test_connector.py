"""Tests for the CRM sync engine using a fake (no-network) Monday client."""

from __future__ import annotations

import json

import pytest

from monday_crm.config import Config
from monday_crm.connector import CRMConnector, _coerce_column_values


class FakeClient:
    """Stand-in for MondayClient that records calls and returns canned data."""

    def __init__(self, existing_items=None):
        self.calls = []
        self._existing = existing_items or []  # list of {"id", "name"}
        self._next_id = 1000

    def execute(self, query, variables=None):
        self.calls.append((query, variables or {}))
        if "items_page" in query:
            return {
                "boards": [{
                    "items_page": {
                        "cursor": None,
                        "items": [
                            {"id": str(i["id"]), "name": i["name"]}
                            for i in self._existing
                        ],
                    }
                }]
            }
        if "create_item" in query:
            self._next_id += 1
            return {"create_item": {"id": str(self._next_id)}}
        if "change_multiple_column_values" in query:
            return {"change_multiple_column_values": {"id": variables["item"]}}
        if "create_update" in query:
            return {"create_update": {"id": "u1"}}
        return {}

    def queries(self):
        return [q for q, _ in self.calls]


def make_config(**overrides) -> Config:
    base = dict(api_token="t", board_id=1, default_group_id="topics")
    base.update(overrides)
    return Config(**base)


def test_coerce_column_values_normalizes_scalars_and_passes_dicts():
    out = _coerce_column_values({
        "num": 25000,
        "ratio": 1.5,
        "flag": True,
        "off": False,
        "status": {"label": "Done"},
        "text": "hello",
    })
    assert out["num"] == "25000"
    assert out["ratio"] == "1.5"
    assert out["flag"] == {"checked": "true"}
    assert out["off"] == {"checked": "false"}
    assert out["status"] == {"label": "Done"}
    assert out["text"] == "hello"


def test_creates_new_item_when_name_not_found():
    client = FakeClient(existing_items=[])
    connector = CRMConnector(client, make_config())
    result = connector.sync({"items": [
        {"name": "Acme", "columns": {"status": {"label": "New"}}, "update": "hi"}
    ]})
    assert result.created == 1
    assert result.failed == 0
    qs = " ".join(client.queries())
    assert "create_item" in qs
    assert "create_update" in qs  # update note posted


def test_updates_existing_item_matched_by_name_case_insensitive():
    client = FakeClient(existing_items=[{"id": 42, "name": "Acme Corp"}])
    connector = CRMConnector(client, make_config())
    result = connector.sync({"items": [
        {"name": "acme corp", "columns": {"deal_value": 100}}
    ]})
    assert result.updated == 1
    assert result.created == 0
    # The update mutation should target the existing id 42.
    change = next(v for q, v in client.calls if "change_multiple_column_values" in q)
    assert change["item"] == "42"
    assert json.loads(change["vals"]) == {"deal_value": "100"}


def test_explicit_item_id_skips_name_lookup():
    client = FakeClient(existing_items=[])
    connector = CRMConnector(client, make_config())
    result = connector.sync({"items": [
        {"name": "Globex", "item_id": 555, "columns": {"deal_value": 1}}
    ]})
    assert result.updated == 1
    change = next(v for q, v in client.calls if "change_multiple_column_values" in q)
    assert change["item"] == "555"


def test_missing_name_is_recorded_as_failure_without_aborting_batch():
    client = FakeClient(existing_items=[])
    connector = CRMConnector(client, make_config())
    result = connector.sync({"items": [
        {"columns": {"x": 1}},
        {"name": "Good", "columns": {"status": {"label": "ok"}}},
    ]})
    assert result.failed == 1
    assert result.created == 1


def test_dry_run_sends_no_mutations():
    client = FakeClient(existing_items=[])
    connector = CRMConnector(client, make_config(dry_run=True))
    result = connector.sync({"items": [
        {"name": "Acme", "columns": {"deal_value": 1}, "update": "note"}
    ]})
    assert result.created == 1
    qs = " ".join(client.queries())
    assert "create_item" not in qs
    assert "create_update" not in qs
    # Only the read-only index build should have run.
    assert all("items_page" in q for q in client.queries())


def test_summary_posts_update_on_named_item():
    client = FakeClient(existing_items=[{"id": 7, "name": "Weekly Summary"}])
    connector = CRMConnector(client, make_config())
    connector.sync({
        "summary": "All good",
        "summary_item_name": "Weekly Summary",
        "items": [],
    })
    update = next(v for q, v in client.calls if "create_update" in q)
    assert update["item"] == "7"
    assert update["body"] == "All good"


def test_update_with_no_columns_is_skipped():
    client = FakeClient(existing_items=[{"id": 9, "name": "Acme"}])
    connector = CRMConnector(client, make_config())
    result = connector.sync({"items": [{"name": "Acme"}]})
    assert result.skipped == 1
    assert "change_multiple_column_values" not in " ".join(client.queries())


def test_column_map_translates_friendly_names_to_ids():
    client = FakeClient(existing_items=[{"id": 5, "name": "Jane Calabrese"}])
    config = make_config(column_map={"firm": "text", "status": "status1"})
    connector = CRMConnector(client, config)
    connector.sync({"items": [
        {"name": "Jane Calabrese", "columns": {
            "firm": "Calabrese & Wood",        # mapped -> text
            "status": {"label": "Contacted"},  # mapped -> status1
            "date4": {"date": "2026-06-02"},   # unmapped -> passed through
        }}
    ]})
    change = next(v for q, v in client.calls if "change_multiple_column_values" in q)
    vals = json.loads(change["vals"])
    assert vals == {
        "text": "Calabrese & Wood",
        "status1": {"label": "Contacted"},
        "date4": {"date": "2026-06-02"},
    }


def test_sync_file_reads_json(tmp_path):
    path = tmp_path / "out.json"
    path.write_text(json.dumps({"items": [
        {"name": "Acme", "columns": {"deal_value": 5}}
    ]}))
    client = FakeClient(existing_items=[])
    connector = CRMConnector(client, make_config())
    result = connector.sync_file(path)
    assert result.created == 1
