from pathlib import Path
from app.database.db import Database
from app.services.market import record_market_transaction, record_price, latest_prices

def test_market_wac_profit(tmp_path):
    db = Database(tmp_path / "market.sqlite3")
    server_id = db.query("SELECT id FROM servers LIMIT 1")[0]["id"]
    character_id = db.execute(
        "INSERT INTO characters(server_id,name,class_name) VALUES (?,?,?)",
        (server_id, "TestKarakter", "Savaşçı")
    )
    record_market_transaction(db, server_id=server_id, character_id=character_id,
        item_name="BUS", transaction_type="BUY", quantity=2, unit_price_coin=1000)
    record_market_transaction(db, server_id=server_id, character_id=character_id,
        item_name="BUS", transaction_type="BUY", quantity=2, unit_price_coin=2000)
    result = record_market_transaction(db, server_id=server_id, character_id=character_id,
        item_name="BUS", transaction_type="SELL", quantity=2, unit_price_coin=2500, fee_coin=100)
    assert result["realized_profit_coin"] == 1900
    assert result["stock_quantity"] == 2

def test_manual_price_observation(tmp_path):
    db = Database(tmp_path / "prices.sqlite3")
    server_id = db.query("SELECT id FROM servers LIMIT 1")[0]["id"]
    record_price(db, server_id, "BES", "SELL", 123456, "MANUAL")
    rows = latest_prices(db, server_id)
    assert rows[0]["name"] == "BES"
    assert rows[0]["price_coin"] == 123456


def test_farm_drop_partial_sale_updates_inventory_and_session_attribution(tmp_path):
    from app.services.market import record_farm_drop_sale
    from app.core.accounting import session_summary
    from datetime import datetime, timezone

    db = Database(tmp_path / "farm-sale.sqlite3")
    server_id = db.query("SELECT id FROM servers LIMIT 1")[0]["id"]
    character_id = db.execute(
        "INSERT INTO characters(server_id,name,class_name) VALUES (?,?,?)",
        (server_id, "FarmKarakter", "Savaşçı"),
    )
    session_id = db.execute(
        "INSERT INTO farm_sessions(server_id,character_id,slot_name,started_at) VALUES (?,?,?,?)",
        (server_id, character_id, "Apostle", datetime.now(timezone.utc).isoformat()),
    )
    with db.transaction() as conn:
        drop_id = conn.execute(
            "INSERT INTO farm_drops(session_id,item_name,quantity,estimated_unit_coin) VALUES (?,?,?,?)",
            (session_id, "BUS", 5, 1000),
        ).lastrowid
        from app.services.market import ensure_item
        item_id = ensure_item(conn, "BUS")
        conn.execute(
            "INSERT INTO inventory_lots(server_id,character_id,item_id,source_type,source_id,quantity_remaining,unit_cost_coin,estimated_unit_value_coin,acquired_at) VALUES (?,?,?,'FARM',?,?,0,?,?)",
            (server_id, character_id, item_id, drop_id, 5, 1000, datetime.now(timezone.utc).isoformat()),
        )
    sale = record_farm_drop_sale(db, drop_id, 2, 2500, 100)
    assert sale == {"gross_coin": 5000, "net_coin": 4900, "remaining_quantity": 3}
    with db.connect() as conn:
        summary = session_summary(conn, session_id)
    assert summary["realized_sales_attributed_to_session"] == 4900
    assert summary["estimated_stock"] == 3000
    assert db.query("SELECT quantity_remaining FROM inventory_lots WHERE source_id=?", (drop_id,))[0][0] == 3
    # Kalan farm stoğu normal pazar satışında da kullanılabilir.
    result = record_market_transaction(db, server_id=server_id, character_id=character_id,
        item_name="BUS", transaction_type="SELL", quantity=1, unit_price_coin=3000)
    assert result["realized_profit_coin"] == 3000

def test_market_sale_of_farm_drop_is_attributed_to_origin_session(tmp_path):
    from app.services.market import record_market_transaction
    from app.core.accounting import session_summary
    from datetime import datetime, timezone

    db = Database(tmp_path / "farm-market-sale.sqlite3")
    server_id = db.query("SELECT id FROM servers LIMIT 1")[0]["id"]
    character_id = db.execute(
        "INSERT INTO characters(server_id,name,class_name) VALUES (?,?,?)",
        (server_id, "PazarKarakter", "Savaşçı"),
    )
    session_id = db.execute(
        "INSERT INTO farm_sessions(server_id,character_id,slot_name,started_at) VALUES (?,?,?,?)",
        (server_id, character_id, "Apostle", datetime.now(timezone.utc).isoformat()),
    )
    with db.transaction() as conn:
        drop_id = conn.execute(
            "INSERT INTO farm_drops(session_id,item_name,quantity,estimated_unit_coin) VALUES (?,?,?,?)",
            (session_id, "BUS", 4, 500),
        ).lastrowid
        from app.services.market import ensure_item
        item_id = ensure_item(conn, "BUS")
        conn.execute(
            "INSERT INTO inventory_lots(server_id,character_id,item_id,source_type,source_id,quantity_remaining,unit_cost_coin,estimated_unit_value_coin,acquired_at) VALUES (?,?,?,'FARM',?,?,0,?,?)",
            (server_id, character_id, item_id, drop_id, 4, 500, datetime.now(timezone.utc).isoformat()),
        )
    record_market_transaction(db, server_id=server_id, character_id=character_id,
        item_name="BUS", transaction_type="SELL", quantity=3, unit_price_coin=2000, fee_coin=150)
    with db.connect() as conn:
        summary = session_summary(conn, session_id)
    assert summary["realized_sales_attributed_to_session"] == 5850
    assert summary["estimated_stock"] == 500


def test_party_shared_and_personal_income_expense_allocation(tmp_path):
    from app.core.accounting import session_summary, set_party_members
    from datetime import datetime, timezone

    db = Database(tmp_path / "party-accounting.sqlite3")
    server_id = db.query("SELECT id FROM servers LIMIT 1")[0]["id"]
    character_id = db.execute(
        "INSERT INTO characters(server_id,name,class_name) VALUES (?,?,?)",
        (server_id, "BenimKarakter", "Savaşçı"),
    )
    session_id = db.execute(
        "INSERT INTO farm_sessions(server_id,character_id,slot_name,started_at,party_size) VALUES (?,?,?,?,2)",
        (server_id, character_id, "Apostle", datetime.now(timezone.utc).isoformat()),
    )
    with db.transaction() as conn:
        set_party_members(conn, session_id, [
            {"member_name": "BenimKarakter", "share_weight": 1, "is_self": True},
            {"member_name": "PartiArkadaşı", "share_weight": 1, "is_self": False},
        ])
        shared_drop = conn.execute(
            "INSERT INTO farm_drops(session_id,item_name,quantity,estimated_unit_coin,is_shared) VALUES (?,?,?,?,1)",
            (session_id, "BUS", 1, 0),
        ).lastrowid
        private_drop = conn.execute(
            "INSERT INTO farm_drops(session_id,item_name,quantity,estimated_unit_coin,is_shared) VALUES (?,?,?,?,0)",
            (session_id, "GB", 1, 0),
        ).lastrowid
        conn.execute(
            "INSERT INTO farm_drop_sales(drop_id,quantity,unit_price_coin,gross_coin,fee_coin,net_coin,sold_at) VALUES (?,?,?, ?,0,?,?)",
            (shared_drop, 1, 10000, 10000, 10000, datetime.now(timezone.utc).isoformat()),
        )
        conn.execute(
            "INSERT INTO farm_drop_sales(drop_id,quantity,unit_price_coin,gross_coin,fee_coin,net_coin,sold_at) VALUES (?,?,?, ?,0,?,?)",
            (private_drop, 1, 2000, 2000, 2000, datetime.now(timezone.utc).isoformat()),
        )
        conn.execute(
            "INSERT INTO farm_expenses(session_id,category,total_cost_coin,unit_cost_coin,is_shared) VALUES (?,?,?,?,1)",
            (session_id, "Genie", 2000, 2000),
        )
        conn.execute(
            "INSERT INTO farm_expenses(session_id,category,total_cost_coin,unit_cost_coin,is_shared) VALUES (?,?,?,?,0)",
            (session_id, "Pot", 500, 500),
        )
        summary = session_summary(conn, session_id)
    assert summary["realized_sales_attributed_to_session"] == 12000
    assert summary["expenses"] == 2500
    assert summary["realized_net_session_attribution"] == 9500
    assert summary["self_sales_share"] == 7000
    assert summary["self_expense_share"] == 1500
    assert summary["self_realized_net"] == 5500
    assert summary["other_members_net_share"] == 4000


def test_party_member_validation_requires_exactly_one_self(tmp_path):
    from app.core.accounting import set_party_members
    import pytest
    db = Database(tmp_path / "party-validation.sqlite3")
    server_id = db.query("SELECT id FROM servers LIMIT 1")[0]["id"]
    character_id = db.execute("INSERT INTO characters(server_id,name) VALUES (?,?)", (server_id, "Test"))
    session_id = db.execute("INSERT INTO farm_sessions(server_id,character_id,slot_name,started_at) VALUES (?,?,?,?)", (server_id, character_id, "Slot", "2026-01-01T00:00:00+00:00"))
    with db.transaction() as conn:
        with pytest.raises(ValueError):
            set_party_members(conn, session_id, [{"member_name": "A", "is_self": False}])


def test_farm_drop_sales_can_be_reported_by_sale_period(tmp_path):
    from app.services.market import farm_drop_sales_by_period
    from datetime import datetime, timezone
    db = Database(tmp_path / "sale-period.sqlite3")
    server_id = db.query("SELECT id FROM servers LIMIT 1")[0]["id"]
    character_id = db.execute("INSERT INTO characters(server_id,name) VALUES (?,?)", (server_id, "Karakter"))
    session_id = db.execute("INSERT INTO farm_sessions(server_id,character_id,slot_name,started_at) VALUES (?,?,?,?)", (server_id, character_id, "Slot", "2026-11-01T00:00:00+00:00"))
    with db.transaction() as conn:
        drop_id = conn.execute("INSERT INTO farm_drops(session_id,item_name,quantity,estimated_unit_coin) VALUES (?,?,?,?)", (session_id, "BUS", 2, 0)).lastrowid
        conn.execute("INSERT INTO farm_drop_sales(drop_id,quantity,unit_price_coin,gross_coin,fee_coin,net_coin,sold_at) VALUES (?,?,?,?,?,?,?)", (drop_id, 1, 5000, 5000, 100, 4900, "2026-11-15T12:00:00+00:00"))
    report = farm_drop_sales_by_period(db, "2026-11-01", "2026-12-01", server_id)
    assert report == {"net_coin": 4900, "quantity": 1, "sale_count": 1}
