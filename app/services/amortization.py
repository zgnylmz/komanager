from datetime import datetime, timedelta


def _dt(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.astimezone()
    return parsed


def create_timed_expense(db, *, server_id: int, character_id: int, category: str,
                         description: str, total_cost_coin: int, duration_minutes: int,
                         starts_at: str | None = None, is_shared: bool = False) -> int:
    """Register a prepaid, time-limited cost (e.g. Genie) for one character."""
    if total_cost_coin < 0:
        raise ValueError("Gider tutarı negatif olamaz.")
    if duration_minutes <= 0:
        raise ValueError("Kullanım süresi sıfırdan büyük olmalı.")
    start = starts_at or datetime.now().astimezone().isoformat(timespec="seconds")
    _dt(start)
    with db.transaction() as conn:
        owner = conn.execute("SELECT server_id FROM characters WHERE id=?", (character_id,)).fetchone()
        if not owner or int(owner["server_id"]) != int(server_id):
            raise ValueError("Karakter seçilen sunucuya ait değil.")
        cur = conn.execute(
            """INSERT INTO timed_expenses(server_id,character_id,category,description,total_cost_coin,
                      duration_minutes,starts_at,ends_at,is_shared)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (server_id, character_id, category, description, total_cost_coin, duration_minutes,
             start, (_dt(start) + timedelta(minutes=duration_minutes)).isoformat(timespec="seconds"),
             int(is_shared)),
        )
        return int(cur.lastrowid)


def timed_expense_allocations(conn, session_id: int, *, now: datetime | None = None) -> list[dict]:
    session = conn.execute(
        "SELECT * FROM farm_sessions WHERE id=?", (session_id,)
    ).fetchone()
    if not session:
        raise ValueError("Farm seansı bulunamadı.")
    start = _dt(session["started_at"])
    end = _dt(session["ended_at"]) if session["ended_at"] else (now or datetime.now().astimezone())
    if end <= start:
        return []
    rows = conn.execute(
        """SELECT * FROM timed_expenses WHERE server_id=? AND character_id=?
           AND starts_at < ? AND ends_at > ? ORDER BY id""",
        (session["server_id"], session["character_id"], end.isoformat(), start.isoformat()),
    ).fetchall()
    result = []
    for row in rows:
        cost_start, cost_end = _dt(row["starts_at"]), _dt(row["ends_at"])
        overlap = max(0.0, (min(end, cost_end) - max(start, cost_start)).total_seconds())
        covered = (cost_end - cost_start).total_seconds()
        if overlap <= 0 or covered <= 0:
            continue
        allocated = round(int(row["total_cost_coin"]) * overlap / covered)
        result.append({"id": int(row["id"]), "category": row["category"],
                       "description": row["description"], "allocated_coin": allocated,
                       "is_shared": bool(row["is_shared"]), "overlap_seconds": overlap})
    return result
