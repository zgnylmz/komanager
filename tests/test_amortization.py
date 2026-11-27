from datetime import datetime, timedelta
from pathlib import Path

from app.database.db import Database
from app.services.amortization import create_timed_expense, timed_expense_allocations
from app.core.accounting import session_summary


def setup_db(tmp_path: Path):
    db = Database(tmp_path / "test.sqlite3")
    sid = db.query("SELECT id FROM servers LIMIT 1")[0]["id"]
    cid = db.execute("INSERT INTO characters(server_id,name,class_name) VALUES (?,?,?)", (sid, "TestChar", "Savaşçı"))
    return db, sid, cid


def test_timed_expense_allocated_by_overlap(tmp_path):
    db, sid, cid = setup_db(tmp_path)
    start = datetime.now().astimezone().replace(microsecond=0)
    end = start + timedelta(hours=3)
    session_id = db.execute(
        "INSERT INTO farm_sessions(server_id,character_id,slot_name,started_at,ended_at,status) VALUES (?,?,?,?,?,'closed')",
        (sid, cid, "Test Slot", start.isoformat(), end.isoformat()),
    )
    expense_start = start + timedelta(hours=1)
    create_timed_expense(db, server_id=sid, character_id=cid, category="Genie", description="24 saat",
                         total_cost_coin=2400, duration_minutes=24*60, starts_at=expense_start.isoformat())
    with db.connect() as conn:
        allocations = timed_expense_allocations(conn, session_id)
        summary = session_summary(conn, session_id)
    assert len(allocations) == 1
    assert allocations[0]["allocated_coin"] == 200
    assert summary["timed_expenses"] == 200
    assert summary["expenses"] == 200
    assert summary["self_realized_net"] == -200


def test_no_allocation_when_no_session_overlap(tmp_path):
    db, sid, cid = setup_db(tmp_path)
    start = datetime.now().astimezone().replace(microsecond=0)
    session_id = db.execute(
        "INSERT INTO farm_sessions(server_id,character_id,slot_name,started_at,ended_at,status) VALUES (?,?,?,?,?,'closed')",
        (sid, cid, "Test Slot", start.isoformat(), (start + timedelta(hours=1)).isoformat()),
    )
    create_timed_expense(db, server_id=sid, character_id=cid, category="Genie", description="sonra",
                         total_cost_coin=1000, duration_minutes=60,
                         starts_at=(start + timedelta(hours=2)).isoformat())
    with db.connect() as conn:
        assert timed_expense_allocations(conn, session_id) == []
