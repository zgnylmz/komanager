from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from app.core.coin import parse_coin


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def ensure_item(conn, name: str, category: str = "") -> int:
    name = name.strip()
    if not name:
        raise ValueError("Ürün adı boş olamaz.")
    conn.execute(
        "INSERT INTO items(name, category) VALUES (?, ?) "
        "ON CONFLICT(name) DO UPDATE SET category=CASE WHEN excluded.category='' THEN items.category ELSE excluded.category END",
        (name, category),
    )
    return int(conn.execute("SELECT id FROM items WHERE name=?", (name,)).fetchone()["id"])


def record_price(db, server_id: int, item_name: str, price_type: str,
                 price_coin: int, source: str = "MANUAL", note: str = ""):
    if price_type not in ("BUY", "SELL"):
        raise ValueError("Fiyat türü alış veya satış olmalı.")
    if source not in ("MANUAL", "AUTOMATIC"):
        raise ValueError("Fiyat kaynağı geçersiz.")
    if price_coin < 0:
        raise ValueError("Fiyat negatif olamaz.")
    with db.transaction() as conn:
        item_id = ensure_item(conn, item_name)
        conn.execute(
            """INSERT INTO price_observations
               (server_id,item_id,price_type,price_coin,source,note,observed_at)
               VALUES (?,?,?,?,?,?,?)""",
            (server_id, item_id, price_type, int(price_coin), source, note, _now()),
        )


def _stock(conn, server_id: int, character_id, item_id: int):
    row = conn.execute(
        """SELECT COALESCE(SUM(quantity_remaining),0) AS qty,
                  COALESCE(SUM(quantity_remaining*unit_cost_coin),0) AS cost
           FROM inventory_lots
           WHERE server_id=? AND item_id=?
             AND ((character_id IS NULL AND ? IS NULL) OR character_id=?)""",
        (server_id, item_id, character_id, character_id),
    ).fetchone()
    return int(row["qty"]), int(row["cost"])


def record_market_transaction(db, *, server_id: int, character_id,
                               item_name: str, transaction_type: str,
                               quantity: int, unit_price_coin: int,
                               fee_coin: int = 0, occurred_at: str | None = None,
                               note: str = ""):
    """Alışta stok lotu açar; satışta ağırlıklı ortalama maliyetle kârı hesaplar."""
    if transaction_type not in ("BUY", "SELL"):
        raise ValueError("İşlem türü alış veya satış olmalı.")
    if quantity <= 0 or unit_price_coin < 0 or fee_coin < 0:
        raise ValueError("Adet pozitif, fiyat ve kesinti sıfır veya daha büyük olmalı.")
    occurred_at = occurred_at or _now()
    gross = quantity * int(unit_price_coin)
    if fee_coin > gross:
        raise ValueError("Kesinti brüt satış tutarını aşamaz.")

    with db.transaction() as conn:
        item_id = ensure_item(conn, item_name)
        stock_qty, stock_cost = _stock(conn, server_id, character_id, item_id)
        if transaction_type == "BUY":
            net_profit = 0
            conn.execute(
                """INSERT INTO inventory_lots
                   (server_id,character_id,item_id,source_type,source_id,
                    quantity_remaining,unit_cost_coin,estimated_unit_value_coin,acquired_at)
                   VALUES (?,?,?,'MARKET',NULL,?,?,?,?)""",
                (server_id, character_id, item_id, quantity, unit_price_coin,
                 unit_price_coin, occurred_at),
            )
        else:
            if stock_qty < quantity:
                raise ValueError(f"Yetersiz stok. Mevcut: {stock_qty}, satış: {quantity}.")
            average_cost = int(
                (Decimal(stock_cost) / Decimal(stock_qty)).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            ) if stock_qty else 0
            cost_of_sale = average_cost * quantity
            net_profit = gross - fee_coin - cost_of_sale
            remaining_to_consume = quantity
            remaining_fee_to_allocate = fee_coin
            lots = conn.execute(
                """SELECT id,quantity_remaining,source_type,source_id FROM inventory_lots
                   WHERE server_id=? AND item_id=?
                     AND ((character_id IS NULL AND ? IS NULL) OR character_id=?)
                     AND quantity_remaining>0
                   ORDER BY acquired_at,id""",
                (server_id, item_id, character_id, character_id),
            ).fetchall()
            # FIFO lot azaltımı stok takibi içindir; kâr maliyeti yine WAC ile hesaplanır.
            # Farm kaynaklı lotlardan satılan miktar ayrıca farm seansına atfedilir.
            for lot in lots:
                if remaining_to_consume <= 0:
                    break
                take = min(int(lot["quantity_remaining"]), remaining_to_consume)
                conn.execute(
                    "UPDATE inventory_lots SET quantity_remaining=quantity_remaining-? WHERE id=?",
                    (take, lot["id"]),
                )
                if take == remaining_to_consume:
                    allocated_fee = remaining_fee_to_allocate
                else:
                    allocated_fee = int((Decimal(fee_coin) * Decimal(take) / Decimal(quantity)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                allocated_fee = min(allocated_fee, remaining_fee_to_allocate, take * int(unit_price_coin))
                if lot["source_type"] == "FARM" and lot["source_id"] is not None:
                    allocated_gross = take * int(unit_price_coin)
                    conn.execute(
                        """INSERT INTO farm_drop_sales
                           (drop_id,quantity,unit_price_coin,gross_coin,fee_coin,net_coin,sold_at)
                           VALUES (?,?,?,?,?,?,?)""",
                        (lot["source_id"],take,unit_price_coin,allocated_gross,allocated_fee,
                         allocated_gross-allocated_fee,occurred_at),
                    )
                remaining_fee_to_allocate -= allocated_fee
                remaining_to_consume -= take
            remaining_qty = stock_qty - quantity
            remaining_cost = max(stock_cost - cost_of_sale, 0)
            if remaining_qty:
                remaining_average = int(
                    (Decimal(remaining_cost) / Decimal(remaining_qty)).quantize(
                        Decimal("1"), rounding=ROUND_HALF_UP
                    )
                )
                conn.execute(
                    """UPDATE inventory_lots SET unit_cost_coin=?
                       WHERE server_id=? AND item_id=? AND quantity_remaining>0
                         AND ((character_id IS NULL AND ? IS NULL) OR character_id=?)""",
                    (remaining_average, server_id, item_id, character_id, character_id),
                )

        conn.execute(
            """INSERT INTO market_transactions
               (server_id,character_id,item_id,transaction_type,quantity,
                unit_price_coin,gross_coin,fee_coin,occurred_at,note,realized_profit_coin)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (server_id, character_id, item_id, transaction_type, quantity,
             unit_price_coin, gross, fee_coin, occurred_at, note, net_profit),
        )
        return {"gross_coin": gross, "realized_profit_coin": net_profit,
                "stock_quantity": stock_qty + quantity if transaction_type == "BUY" else stock_qty - quantity}


def record_farm_drop_sale(db, drop_id: int, quantity: int, unit_price_coin: int,
                          fee_coin: int = 0, sold_at: str | None = None):
    if quantity <= 0 or unit_price_coin < 0 or fee_coin < 0:
        raise ValueError("Adet pozitif, fiyat ve kesinti sıfır veya daha büyük olmalı.")
    sold_at = sold_at or _now()
    with db.transaction() as conn:
        drop = conn.execute(
            """SELECT d.*,s.server_id,s.character_id
               FROM farm_drops d JOIN farm_sessions s ON s.id=d.session_id
               WHERE d.id=?""", (drop_id,)
        ).fetchone()
        if not drop:
            raise ValueError("Drop kaydı bulunamadı.")
        already = conn.execute(
            "SELECT COALESCE(SUM(quantity),0) AS q FROM farm_drop_sales WHERE drop_id=?",
            (drop_id,),
        ).fetchone()["q"]
        remaining = int(drop["quantity"]) - int(already)
        if quantity > remaining:
            raise ValueError(f"Satılabilir miktar {remaining}.")
        gross = quantity * unit_price_coin
        if fee_coin > gross:
            raise ValueError("Kesinti brüt satış tutarını aşamaz.")
        net = gross - fee_coin
        # Farm drop ilk kaydedilirken açılan lotu azalt. Böylece pazar
        # satışlarında yalnızca elde kalan farm stoğu kullanılabilir.
        lot = conn.execute(
            """SELECT id,quantity_remaining FROM inventory_lots
               WHERE source_type='FARM' AND source_id=?
               ORDER BY id LIMIT 1""", (drop_id,)
        ).fetchone()
        if not lot:
            # Önceki sürümde kaydedilmiş drop kayıtları için geriye uyumlu lot oluştur.
            item_id = ensure_item(conn, drop["item_name"])
            conn.execute(
                """INSERT INTO inventory_lots
                   (server_id,character_id,item_id,source_type,source_id,quantity_remaining,
                    unit_cost_coin,estimated_unit_value_coin,acquired_at)
                   VALUES (?,?,?,'FARM',?,?,0,?,?)""",
                (drop["server_id"],drop["character_id"],item_id,drop_id,remaining,
                 drop["estimated_unit_coin"],drop["created_at"]),
            )
            lot = conn.execute("SELECT id,quantity_remaining FROM inventory_lots WHERE source_type='FARM' AND source_id=? ORDER BY id DESC LIMIT 1", (drop_id,)).fetchone()
        if int(lot["quantity_remaining"]) < quantity:
            raise ValueError("Envanter lotunda satılabilir miktar bulunamadı.")
        conn.execute(
            "UPDATE inventory_lots SET quantity_remaining=quantity_remaining-? WHERE id=?",
            (quantity, lot["id"]),
        )
        conn.execute(
            """INSERT INTO farm_drop_sales
               (drop_id,quantity,unit_price_coin,gross_coin,fee_coin,net_coin,sold_at)
               VALUES (?,?,?,?,?,?,?)""",
            (drop_id, quantity, unit_price_coin, gross, fee_coin, net, sold_at),
        )
        return {"gross_coin": gross, "net_coin": net, "remaining_quantity": remaining-quantity}


def get_market_summary(db, server_id: int | None = None):
    where = "WHERE 1=1"
    params = []
    if server_id is not None:
        where += " AND mt.server_id=?"
        params.append(server_id)
    rows = db.query(
        f"""SELECT
             COALESCE(SUM(CASE WHEN transaction_type='SELL' THEN realized_profit_coin ELSE 0 END),0) AS profit,
             COALESCE(SUM(CASE WHEN transaction_type='BUY' THEN gross_coin ELSE 0 END),0) AS purchases,
             COALESCE(SUM(CASE WHEN transaction_type='SELL' THEN gross_coin-fee_coin ELSE 0 END),0) AS sales
            FROM market_transactions mt {where}""", tuple(params)
    )
    return dict(rows[0])


def latest_prices(db, server_id: int):
    return db.query(
        """SELECT i.name, p.price_type, p.price_coin, p.source, p.observed_at
           FROM price_observations p
           JOIN items i ON i.id=p.item_id
           JOIN (SELECT item_id,price_type,source,MAX(id) AS max_id
                 FROM price_observations WHERE server_id=?
                 GROUP BY item_id,price_type,source) latest ON latest.max_id=p.id
           WHERE p.server_id=? ORDER BY i.name,p.price_type,p.source""",
        (server_id, server_id),
    )


def automatic_price_payload_to_coin(value):
    """JSON fiyat alanı sayısal Coin veya 6.3m gibi metin olabilir."""
    if isinstance(value, (int, float)):
        if value < 0:
            raise ValueError("Otomatik fiyat negatif olamaz.")
        return int(value)
    return parse_coin(str(value))


def farm_drop_sales_by_period(db, start_at: str, end_at: str, server_id: int | None = None):
    """Satış tarihine göre gerçekleşen farm drop gelirini raporlar."""
    where = "WHERE fds.sold_at>=? AND fds.sold_at<?"
    params = [start_at, end_at]
    if server_id is not None:
        where += " AND fs.server_id=?"
        params.append(server_id)
    row = db.query(
        f"""SELECT COALESCE(SUM(fds.net_coin),0) AS net_coin,
                   COALESCE(SUM(fds.quantity),0) AS quantity,
                   COUNT(fds.id) AS sale_count
            FROM farm_drop_sales fds
            JOIN farm_drops fd ON fd.id=fds.drop_id
            JOIN farm_sessions fs ON fs.id=fd.session_id {where}""",
        tuple(params),
    )[0]
    return dict(row)
