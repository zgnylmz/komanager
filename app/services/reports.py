from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from app.core.accounting import session_summary


def farm_report_rows(db, *, server_id: int | None = None) -> list[dict]:
    """Return farm-session performance. Each farm sale is counted once by source session."""
    sql = """SELECT fs.id,fs.started_at,fs.ended_at,fs.slot_name,c.name AS character_name,
                    fs.server_id
             FROM farm_sessions fs JOIN characters c ON c.id=fs.character_id"""
    params: tuple = ()
    if server_id is not None:
        sql += " WHERE fs.server_id=?"
        params = (server_id,)
    sql += " ORDER BY fs.started_at,fs.id"
    sessions = db.query(sql, params)
    result = []
    with db.connect() as conn:
        for row in sessions:
            summary = session_summary(conn, int(row["id"]))
            result.append({
                "session_id": int(row["id"]),
                "started_at": row["started_at"],
                "slot_name": row["slot_name"],
                "character_name": row["character_name"],
                "hours": summary["hours"],
                "sales_coin": summary["realized_sales_attributed_to_session"],
                "expenses_coin": summary["expenses"],
                "net_coin": summary["realized_net_session_attribution"],
                "self_net_coin": summary["self_realized_net"],
                "hourly_net_coin": summary["hourly_realized_net"],
                "estimated_stock_coin": summary["estimated_stock"],
            })
    return result


def slot_profitability(db, *, server_id: int | None = None) -> list[dict]:
    grouped: dict[str, dict] = defaultdict(lambda: {"sessions": 0, "hours": 0.0, "net": 0, "self_net": 0})
    for row in farm_report_rows(db, server_id=server_id):
        item = grouped[row["slot_name"]]
        item["sessions"] += 1
        item["hours"] += row["hours"]
        item["net"] += row["net_coin"]
        item["self_net"] += row["self_net_coin"]
    return [
        {"slot_name": name, **values,
         "hourly_net": values["net"] / values["hours"] if values["hours"] else 0.0}
        for name, values in sorted(grouped.items(), key=lambda pair: pair[1]["net"], reverse=True)
    ]


def character_profitability(db, *, server_id: int | None = None) -> list[dict]:
    rows = db.query(
        """SELECT fs.character_id,c.name AS character_name,fs.server_id,COUNT(*) AS sessions
           FROM farm_sessions fs JOIN characters c ON c.id=fs.character_id
           WHERE (? IS NULL OR fs.server_id=?)
           GROUP BY fs.character_id,c.name,fs.server_id ORDER BY c.name""",
        (server_id, server_id),
    )
    result = []
    by_character: dict[int, list[dict]] = defaultdict(list)
    for row in farm_report_rows(db, server_id=server_id):
        session = db.query("SELECT character_id FROM farm_sessions WHERE id=?", (row["session_id"],))[0]
        by_character[int(session["character_id"])].append(row)
    for row in rows:
        sessions = by_character[int(row["character_id"])]
        hours = sum(x["hours"] for x in sessions)
        net = sum(x["net_coin"] for x in sessions)
        self_net = sum(x["self_net_coin"] for x in sessions)
        result.append({"character_name": row["character_name"], "sessions": len(sessions),
                       "hours": hours, "net_coin": net, "self_net_coin": self_net,
                       "hourly_net_coin": net / hours if hours else 0.0})
    return sorted(result, key=lambda x: x["net_coin"], reverse=True)


def daily_farm_trend(db, *, server_id: int | None = None) -> list[dict]:
    """Daily trend by farm-session start date (not sale date)."""
    grouped: dict[str, dict] = defaultdict(lambda: {"net_coin": 0, "sessions": 0})
    for row in farm_report_rows(db, server_id=server_id):
        try:
            day = datetime.fromisoformat(row["started_at"]).date().isoformat()
        except (TypeError, ValueError):
            continue
        grouped[day]["net_coin"] += row["net_coin"]
        grouped[day]["sessions"] += 1
    return [{"date": day, **values} for day, values in sorted(grouped.items())]


def market_profit_by_day(db, *, server_id: int | None = None) -> list[dict]:
    sql = """SELECT substr(occurred_at,1,10) AS date,
                    SUM(CASE WHEN transaction_type='SELL' THEN realized_profit_coin ELSE 0 END) AS profit_coin,
                    SUM(CASE WHEN transaction_type='BUY' THEN gross_coin ELSE 0 END) AS purchases_coin,
                    SUM(CASE WHEN transaction_type='SELL' THEN gross_coin-fee_coin ELSE 0 END) AS sales_coin
             FROM market_transactions"""
    params: tuple = ()
    if server_id is not None:
        sql += " WHERE server_id=?"
        params = (server_id,)
    sql += " GROUP BY substr(occurred_at,1,10) ORDER BY date"
    return [dict(row) for row in db.query(sql, params)]
