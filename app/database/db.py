import sqlite3
from contextlib import contextmanager
from pathlib import Path
from app.config import DB_PATH, ensure_user_dirs

SCHEMA = r"""
CREATE TABLE IF NOT EXISTS servers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    game_type TEXT NOT NULL DEFAULT 'USKO',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS characters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL REFERENCES servers(id) ON DELETE RESTRICT,
    name TEXT NOT NULL,
    class_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(server_id, name)
);
CREATE TABLE IF NOT EXISTS farm_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL REFERENCES servers(id),
    character_id INTEGER NOT NULL REFERENCES characters(id),
    slot_name TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    party_size INTEGER NOT NULL DEFAULT 1 CHECK(party_size >= 1),
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','closed')),
    notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS farm_drops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES farm_sessions(id) ON DELETE CASCADE,
    item_name TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    estimated_unit_coin INTEGER NOT NULL DEFAULT 0 CHECK(estimated_unit_coin >= 0),
    is_shared INTEGER NOT NULL DEFAULT 1 CHECK(is_shared IN (0,1)),
    sold_at TEXT,
    sale_gross_coin INTEGER,
    sale_fee_coin INTEGER NOT NULL DEFAULT 0,
    sale_net_coin INTEGER,
    sale_reference TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS farm_expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES farm_sessions(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    quantity REAL NOT NULL DEFAULT 1,
    unit_cost_coin INTEGER NOT NULL CHECK(unit_cost_coin >= 0),
    total_cost_coin INTEGER NOT NULL CHECK(total_cost_coin >= 0),
    is_shared INTEGER NOT NULL DEFAULT 0 CHECK(is_shared IN (0,1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS party_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES farm_sessions(id) ON DELETE CASCADE,
    member_name TEXT NOT NULL,
    share_weight REAL NOT NULL DEFAULT 1 CHECK(share_weight > 0),
    is_self INTEGER NOT NULL DEFAULT 0 CHECK(is_self IN (0,1))
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS market_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL REFERENCES servers(id),
    character_id INTEGER REFERENCES characters(id),
    item_id INTEGER NOT NULL REFERENCES items(id),
    transaction_type TEXT NOT NULL CHECK(transaction_type IN ('BUY','SELL')),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price_coin INTEGER NOT NULL CHECK(unit_price_coin >= 0),
    gross_coin INTEGER NOT NULL CHECK(gross_coin >= 0),
    fee_coin INTEGER NOT NULL DEFAULT 0 CHECK(fee_coin >= 0),
    occurred_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    realized_profit_coin INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS inventory_lots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL REFERENCES servers(id),
    character_id INTEGER REFERENCES characters(id),
    item_id INTEGER NOT NULL REFERENCES items(id),
    source_type TEXT NOT NULL CHECK(source_type IN ('FARM','MARKET')),
    source_id INTEGER,
    quantity_remaining INTEGER NOT NULL CHECK(quantity_remaining >= 0),
    unit_cost_coin INTEGER NOT NULL DEFAULT 0 CHECK(unit_cost_coin >= 0),
    estimated_unit_value_coin INTEGER NOT NULL DEFAULT 0 CHECK(estimated_unit_value_coin >= 0),
    acquired_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cash_movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL REFERENCES servers(id),
    character_id INTEGER REFERENCES characters(id),
    movement_type TEXT NOT NULL,
    amount_coin INTEGER NOT NULL CHECK(amount_coin >= 0),
    occurred_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS price_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    price_type TEXT NOT NULL CHECK(price_type IN ('BUY','SELL')),
    price_coin INTEGER NOT NULL CHECK(price_coin >= 0),
    source TEXT NOT NULL CHECK(source IN ('MANUAL','AUTOMATIC')),
    note TEXT NOT NULL DEFAULT '',
    observed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS farm_drop_sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    drop_id INTEGER NOT NULL REFERENCES farm_drops(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price_coin INTEGER NOT NULL CHECK(unit_price_coin >= 0),
    gross_coin INTEGER NOT NULL CHECK(gross_coin >= 0),
    fee_coin INTEGER NOT NULL DEFAULT 0 CHECK(fee_coin >= 0),
    net_coin INTEGER NOT NULL CHECK(net_coin >= 0),
    sold_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS timed_expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
    character_id INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    total_cost_coin INTEGER NOT NULL CHECK(total_cost_coin >= 0),
    duration_minutes INTEGER NOT NULL CHECK(duration_minutes > 0),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    is_shared INTEGER NOT NULL DEFAULT 0 CHECK(is_shared IN (0,1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_timed_expenses_character_period
    ON timed_expenses(character_id, starts_at, ends_at);
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_sessions_character_date ON farm_sessions(character_id, started_at);
CREATE INDEX IF NOT EXISTS idx_drops_session ON farm_drops(session_id);
CREATE INDEX IF NOT EXISTS idx_market_item_date ON market_transactions(item_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_inventory_item ON inventory_lots(item_id, server_id);
CREATE INDEX IF NOT EXISTS idx_prices_server_item ON price_observations(server_id,item_id,observed_at);
CREATE INDEX IF NOT EXISTS idx_drop_sales_drop ON farm_drop_sales(drop_id,sold_at);
CREATE INDEX IF NOT EXISTS idx_party_session ON party_members(session_id);
"""

class Database:
    def __init__(self, path: Path | None = None):
        ensure_user_dirs()
        self.path = Path(path) if path is not None else DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.migration_backup = None
        if self.path.exists() and self._schema_needs_migration_backup():
            # Migration öncesi tutarlı SQLite yedeği alınır; yedek başarısızsa
            # veritabanı şemasına dokunulmaz.
            from app.services.backup import create_sqlite_backup
            self.migration_backup = create_sqlite_backup(db_path=self.path)
        self.initialize()

    def _schema_needs_migration_backup(self) -> bool:
        try:
            with sqlite3.connect(self.path) as conn:
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
                ).fetchone()
                if not exists:
                    return True
                row = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
                return int(row[0]) < 4
        except sqlite3.DatabaseError:
            # Bozuk/eski bir dosyanın üzerine yazmak yerine backup denemesi
            # yapılır; SQLite backup başarısız olursa başlangıç durdurulur.
            return True

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    def initialize(self):
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            # Additive migration: existing installations retain their data.
            market_columns = {row[1] for row in conn.execute("PRAGMA table_info(market_transactions)")}
            if "realized_profit_coin" not in market_columns:
                conn.execute("ALTER TABLE market_transactions ADD COLUMN realized_profit_coin INTEGER NOT NULL DEFAULT 0")
            conn.execute("INSERT OR IGNORE INTO schema_migrations(version) VALUES (1)")
            conn.execute("INSERT OR IGNORE INTO schema_migrations(version) VALUES (2)")
            conn.execute("INSERT OR IGNORE INTO schema_migrations(version) VALUES (3)")
            conn.execute("INSERT OR IGNORE INTO schema_migrations(version) VALUES (4)")
            conn.execute("INSERT OR IGNORE INTO app_settings(key,value) VALUES ('currency_unit','GB')")
            conn.execute("INSERT OR IGNORE INTO app_settings(key,value) VALUES ('price_tracking_mode','BOTH')")
            conn.execute("INSERT OR IGNORE INTO app_settings(key,value) VALUES ('language','tr-TR')")
            conn.execute("INSERT OR IGNORE INTO servers(name,game_type) VALUES ('USKO - Sunucu 1','USKO')")

    @contextmanager
    def transaction(self):
        conn = self.connect()
        try:
            conn.execute("BEGIN")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def query(self, sql, params=()):
        with self.connect() as conn:
            return conn.execute(sql, params).fetchall()

    def execute(self, sql, params=()):
        with self.transaction() as conn:
            cur = conn.execute(sql, params)
            return cur.lastrowid
