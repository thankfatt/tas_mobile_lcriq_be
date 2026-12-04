import pytest

from api.idempotency import (
    CommandIdempotencyStore,
    IdempotencyConflictError,
)


COMMAND_ID = "94dfc7a2-c334-40ab-8c50-08381d0af021"


def test_completed_command_is_replayed_after_store_restart(tmp_path):
    database_path = str(tmp_path / "commands.sqlite3")
    first_store = CommandIdempotencyStore(database_path)
    claim = first_store.claim(COMMAND_ID, "LCR-1", "START", {"preset_field": 5})
    assert claim.claimed is True
    first_store.complete(
        COMMAND_ID,
        status="COMPLETED",
        response={"success": True, "state": "ACTIVE"},
    )

    restarted_store = CommandIdempotencyStore(database_path)
    replay = restarted_store.claim(
        COMMAND_ID,
        "LCR-1",
        "START",
        {"preset_field": 5},
    )

    assert replay.claimed is False
    assert replay.status == "COMPLETED"
    assert replay.response == {"success": True, "state": "ACTIVE"}


def test_pending_command_is_not_claimed_again_after_restart(tmp_path):
    database_path = str(tmp_path / "commands.sqlite3")
    CommandIdempotencyStore(database_path).claim(
        COMMAND_ID,
        "LCR-1",
        "END",
        {},
    )

    replay = CommandIdempotencyStore(database_path).claim(
        COMMAND_ID,
        "LCR-1",
        "END",
        {},
    )

    assert replay.claimed is False
    assert replay.status == "PENDING"
    assert replay.response is None


def test_command_id_cannot_be_reused_for_another_payload(tmp_path):
    store = CommandIdempotencyStore(str(tmp_path / "commands.sqlite3"))
    store.claim(COMMAND_ID, "LCR-1", "START", {"preset_field": 5})

    with pytest.raises(IdempotencyConflictError):
        store.claim(COMMAND_ID, "LCR-1", "START", {"preset_field": 6})


def test_command_id_can_be_reclaimed_after_retention_expires(
    tmp_path, monkeypatch
):
    from datetime import timedelta

    import api.idempotency as idempotency

    monkeypatch.setattr(idempotency, "_RETENTION", timedelta(seconds=-1))
    store = CommandIdempotencyStore(str(tmp_path / "commands.sqlite3"))
    assert store.claim(COMMAND_ID, "LCR-1", "START", {}).claimed is True

    assert store.claim(COMMAND_ID, "LCR-1", "START", {}).claimed is True
