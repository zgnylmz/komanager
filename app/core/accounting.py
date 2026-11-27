from datetime import datetime
from app.services.amortization import timed_expense_allocations


def _party_weights(conn, session_id: int, character_name: str):
    rows = conn.execute(
        "SELECT member_name,share_weight,is_self FROM party_members WHERE session_id=? ORDER BY id",
        (session_id,),
    ).fetchall()
    if not rows:
        return [{"member_name": character_name, "share_weight": 1.0, "is_self": 1}]
    total = sum(float(row["share_weight"]) for row in rows)
    if total <= 0:
        raise ValueError("Parti paylaşım ağırlığı sıfır olamaz.")
    return [dict(row) for row in rows]


def session_summary(conn, session_id: int):
    session = conn.execute(
        "SELECT fs.*,c.name AS character_name FROM farm_sessions fs JOIN characters c ON c.id=fs.character_id WHERE fs.id=?",
        (session_id,),
    ).fetchone()
    if not session:
        raise ValueError("Farm seansı bulunamadı.")

    party = _party_weights(conn, session_id, session["character_name"])
    total_weight = sum(float(member["share_weight"]) for member in party)
    self_members = [member for member in party if int(member["is_self"])]
    self_weight = sum(float(member["share_weight"]) for member in self_members)
    self_ratio = self_weight / total_weight if total_weight else 1.0

    drops = conn.execute(
        """SELECT d.id,d.quantity,d.estimated_unit_coin,d.is_shared,
                  COALESCE(SUM(fs.quantity),0) AS sold_qty,
                  COALESCE(SUM(fs.net_coin),0) AS sold_net
           FROM farm_drops d LEFT JOIN farm_drop_sales fs ON fs.drop_id=d.id
           WHERE d.session_id=? GROUP BY d.id""", (session_id,)
    ).fetchall()
    estimated_stock = 0
    sold_net = 0
    self_sales = 0
    for drop in drops:
        remaining = max(int(drop["quantity"]) - int(drop["sold_qty"]), 0)
        estimated_stock += remaining * int(drop["estimated_unit_coin"])
        amount = int(drop["sold_net"])
        sold_net += amount
        self_sales += amount * (self_ratio if int(drop["is_shared"]) else 1.0)

    expenses = conn.execute(
        "SELECT total_cost_coin,is_shared FROM farm_expenses WHERE session_id=?", (session_id,)
    ).fetchall()
    timed = timed_expense_allocations(conn, session_id)
    total_expenses = sum(int(row["total_cost_coin"]) for row in expenses) + sum(x["allocated_coin"] for x in timed)
    self_expenses = sum(
        int(row["total_cost_coin"]) * (self_ratio if int(row["is_shared"]) else 1.0)
        for row in expenses
    ) + sum(x["allocated_coin"] * (self_ratio if x["is_shared"] else 1.0) for x in timed)

    start = datetime.fromisoformat(session["started_at"])
    end = datetime.fromisoformat(session["ended_at"]) if session["ended_at"] else datetime.now().astimezone()
    hours = max((end - start).total_seconds() / 3600, 0)
    total_net = sold_net - total_expenses
    self_net = round(self_sales - self_expenses)
    other_net = round(total_net - self_net)
    return {
        "hours": hours,
        "estimated_stock": estimated_stock,
        "realized_sales_attributed_to_session": sold_net,
        "expenses": total_expenses,
        "timed_expenses": sum(x["allocated_coin"] for x in timed),
        "realized_net_session_attribution": total_net,
        "hourly_realized_net": total_net / hours if hours > 0 else 0,
        "self_sales_share": round(self_sales),
        "self_expense_share": round(self_expenses),
        "self_realized_net": self_net,
        "other_members_net_share": other_net,
        "self_hourly_net": self_net / hours if hours > 0 else 0,
        "party_member_count": len(party),
    }


def set_party_members(conn, session_id: int, members: list[dict]):
    """Replace party split. Exactly one member must represent the user's character."""
    if not members:
        raise ValueError("En az bir parti üyesi girilmelidir.")
    if sum(1 for member in members if member.get("is_self")) != 1:
        raise ValueError("Partide tam olarak bir kişi kendi karakteriniz olarak işaretlenmeli.")
    seen = set()
    normalized = []
    for member in members:
        name = str(member.get("member_name", "")).strip()
        weight = float(member.get("share_weight", 1))
        if not name or weight <= 0:
            raise ValueError("Üye adı boş olamaz ve paylaşım ağırlığı pozitif olmalı.")
        key = name.casefold()
        if key in seen:
            raise ValueError(f"Parti üyesi tekrarlanamaz: {name}")
        seen.add(key)
        normalized.append((name, weight, int(bool(member.get("is_self")))))
    conn.execute("DELETE FROM party_members WHERE session_id=?", (session_id,))
    conn.executemany(
        "INSERT INTO party_members(session_id,member_name,share_weight,is_self) VALUES (?,?,?,?)",
        [(session_id, name, weight, is_self) for name, weight, is_self in normalized],
    )
