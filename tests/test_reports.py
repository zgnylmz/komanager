from datetime import datetime, timedelta

from app.database.db import Database
from app.services.reports import (farm_report_rows, slot_profitability,
                                  character_profitability, daily_farm_trend,
                                  market_profit_by_day)


def setup_db(tmp_path):
    db = Database(tmp_path / "reports.sqlite3")
    sid = db.query("SELECT id FROM servers LIMIT 1")[0]["id"]
    cid = db.execute("INSERT INTO characters(server_id,name,class_name) VALUES (?,?,?)", (sid,"Raporcu","Savaşçı"))
    start = datetime.now().astimezone() - timedelta(hours=2)
    fsid = db.execute("INSERT INTO farm_sessions(server_id,character_id,slot_name,started_at,ended_at,status) VALUES (?,?,?,?,?,'closed')",
                      (sid,cid,"Apostle",start.isoformat(),(start+timedelta(hours=1)).isoformat()))
    db.execute("INSERT INTO party_members(session_id,member_name,share_weight,is_self) VALUES (?,?,1,1)", (fsid,"Raporcu"))
    db.execute("INSERT INTO farm_drops(session_id,item_name,quantity,estimated_unit_coin,is_shared) VALUES (?,?,?,?,0)", (fsid,"BUS",2,1000))
    db.execute("INSERT INTO farm_drop_sales(drop_id,quantity,unit_price_coin,gross_coin,fee_coin,net_coin,sold_at) VALUES (1,1,2000,2000,0,2000,?)", (start.isoformat(),))
    return db, sid


def test_farm_reports_and_grouping(tmp_path):
    db, sid = setup_db(tmp_path)
    rows = farm_report_rows(db, server_id=sid)
    assert len(rows) == 1
    assert rows[0]["net_coin"] == 2000
    assert rows[0]["estimated_stock_coin"] == 1000
    assert slot_profitability(db, server_id=sid)[0]["slot_name"] == "Apostle"
    assert character_profitability(db, server_id=sid)[0]["character_name"] == "Raporcu"
    assert len(daily_farm_trend(db, server_id=sid)) == 1


def test_market_profit_timeline_empty_and_populated(tmp_path):
    db, sid = setup_db(tmp_path)
    assert market_profit_by_day(db, server_id=sid) == []
    item_id = db.execute("INSERT INTO items(name) VALUES (?)", ("Iron Bow",))
    db.execute("INSERT INTO market_transactions(server_id,item_id,transaction_type,quantity,unit_price_coin,gross_coin,fee_coin,occurred_at,realized_profit_coin) VALUES (?,?,?,?,?,?,?,?,?)",
               (sid,item_id,"SELL",1,5000,5000,100,"2026-11-27T12:00:00+03:00",1200))
    market = market_profit_by_day(db, server_id=sid)
    assert market[0]["profit_coin"] == 1200
    assert market[0]["sales_coin"] == 4900
