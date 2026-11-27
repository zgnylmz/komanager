from datetime import datetime
import os
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTabWidget, QTableWidget, QTableWidgetItem, QLineEdit, QComboBox,
    QMessageBox, QFormLayout, QDialog, QDialogButtonBox, QSpinBox,
    QFileDialog, QHeaderView, QCheckBox, QApplication
)
from app.config import APP_VERSION
from app.database.db import Database
from app.core.coin import parse_coin, format_coin
from app.core.accounting import session_summary, set_party_members
from app.services.backup import export_json, import_json
from app.services.amortization import create_timed_expense
from app.services.market import (record_market_transaction, record_price, latest_prices,
                                 get_market_summary, record_farm_drop_sale)
from app.services.reports import (farm_report_rows, slot_profitability,
                                  character_profitability, daily_farm_trend,
                                  market_profit_by_day)
from app.services.update_client import (UPDATE_MANIFEST_URL, fetch_manifest,
                                        update_available, launch_updater)
try:
    import pyqtgraph as pg
except ImportError:
    pg = None

DARK_QSS = """
QWidget { background:#0F141A; color:#E5E7EB; font-size:10pt; }
QMainWindow { background:#0F141A; }
QTabWidget::pane { border:1px solid #263042; background:#121923; }
QTabBar::tab { background:#181E29; padding:10px 16px; margin-right:3px; }
QTabBar::tab:selected { background:#263449; color:#FFFFFF; }
QLineEdit, QComboBox, QSpinBox { background:#181E29; border:1px solid #263042; border-radius:5px; padding:7px; }
QPushButton { background:#263449; border:1px solid #34445D; border-radius:6px; padding:8px 12px; }
QPushButton:hover { background:#334761; }
QTableWidget { background:#121923; alternate-background-color:#181E29; gridline-color:#263042; }
QHeaderView::section { background:#181E29; padding:7px; border:0; }
QLabel#muted { color:#94A3B8; }
"""

class MainWindow(QMainWindow):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.setWindowTitle(f"KO Manager — {APP_VERSION}")
        self.resize(1180, 760)
        update_menu = self.menuBar().addMenu("Yardım")
        check_update_action = update_menu.addAction("Güncellemeleri denetle")
        check_update_action.triggered.connect(self.check_for_updates)
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self._build_dashboard()
        self._build_characters()
        self._build_farm()
        self._build_market()
        self._build_reports()
        self._build_backup()
        self.refresh_all()

    def check_for_updates(self):
        if not UPDATE_MANIFEST_URL:
            self.info("Otomatik güncelleme henüz etkinleştirilmedi. GitHub Releases manifest adresi yayımlama yapılandırmasına eklendiğinde kullanılabilir olacak.")
            return
        try:
            manifest = fetch_manifest()
            if not update_available(manifest):
                self.info("KO Manager güncel.")
                return
            version = manifest["version"]
            answer = QMessageBox.question(
                self, "Güncelleme bulundu",
                f"KO Manager {version} sürümü bulundu. Güncelleme indirilip kurulacak.\n\n"
                "Kurulumdan önce veritabanı yedeği alınacak. Devam edilsin mi?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if answer != QMessageBox.Yes:
                return
            launch_updater(pid=os.getpid())
            self.info("Güncelleyici başlatıldı. Uygulama kapanacak ve kurulum tamamlandığında yeniden açılacak.")
            QApplication.instance().quit()
        except Exception as exc:
            self.error(f"Güncelleme denetlenemedi: {exc}")

    def info(self, text):
        QMessageBox.information(self, "KO Manager", text)

    def error(self, text):
        QMessageBox.critical(self, "Hata", text)

    def _table(self, headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        return table

    def _build_dashboard(self):
        page = QWidget(); layout = QVBoxLayout(page)
        title = QLabel("Genel Bakış"); title.setStyleSheet("font-size:22pt;font-weight:700;")
        layout.addWidget(title)
        self.kpi = QLabel(); self.kpi.setStyleSheet("font-size:12pt;background:#181E29;padding:18px;border:1px solid #263042;border-radius:8px;")
        self.kpi.setWordWrap(True); layout.addWidget(self.kpi)
        layout.addWidget(QLabel("Son farm seansları"))
        self.session_table = self._table(["ID","Sunucu","Karakter","Slot","Başlangıç","Durum"])
        layout.addWidget(self.session_table)
        self.tabs.addTab(page, "Genel Bakış")

    def _build_characters(self):
        page = QWidget(); layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Sunucu ve Karakter Yönetimi"))
        form = QHBoxLayout()
        self.server_name = QLineEdit(); self.server_name.setPlaceholderText("Sunucu adı (örn. Ares)")
        add_server = QPushButton("Sunucu ekle"); add_server.clicked.connect(self.add_server)
        self.char_server = QComboBox()
        self.char_name = QLineEdit(); self.char_name.setPlaceholderText("Karakter adı")
        self.char_class = QComboBox(); self.char_class.addItems(["Savaşçı","Suikastçı","Büyücü","Rahip","Diğer"])
        add_char = QPushButton("Karakter ekle"); add_char.clicked.connect(self.add_character)
        for w in [self.server_name, add_server, self.char_server, self.char_name, self.char_class, add_char]:
            form.addWidget(w)
        layout.addLayout(form)
        self.character_table = self._table(["ID","Sunucu","Karakter","Sınıf"])
        layout.addWidget(self.character_table)
        self.tabs.addTab(page, "Sunucu / Karakter")

    def _build_farm(self):
        page = QWidget(); layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Farm Seansı"))
        form = QFormLayout()
        self.farm_character = QComboBox()
        self.slot = QLineEdit(); self.slot.setPlaceholderText("Örn. Ronark Land — apos")
        self.party_size = QSpinBox(); self.party_size.setRange(1,8); self.party_size.setValue(1)
        self.party_names = QLineEdit(); self.party_names.setPlaceholderText("Diğer parti üyeleri (virgülle ayırın)")
        self.notes = QLineEdit()
        form.addRow("Karakter", self.farm_character)
        form.addRow("Slot", self.slot)
        form.addRow("Parti kişi sayısı", self.party_size)
        form.addRow("Diğer parti üyeleri", self.party_names)
        form.addRow("Not", self.notes)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        start = QPushButton("Seansı başlat"); start.clicked.connect(self.start_session)
        end = QPushButton("Seçili seansı bitir"); end.clicked.connect(self.end_session)
        buttons.addWidget(start); buttons.addWidget(end); layout.addLayout(buttons)
        self.farm_table = self._table(["ID","Karakter","Slot","Başlangıç","Bitiş","Durum","Tahmini stok","Seans neti","Karakter payı net"])
        layout.addWidget(self.farm_table)
        layout.addWidget(QLabel("Seçili seansa drop ekle"))
        drop_row = QHBoxLayout()
        self.drop_item = QLineEdit(); self.drop_item.setPlaceholderText("Item")
        self.drop_qty = QSpinBox(); self.drop_qty.setRange(1,100000); self.drop_qty.setValue(1)
        self.drop_value = QLineEdit(); self.drop_value.setPlaceholderText("Tahmini birim değer (örn. 3m)")
        self.drop_shared = QCheckBox("Partiyle paylaşılır"); self.drop_shared.setChecked(True)
        add_drop = QPushButton("Drop ekle"); add_drop.clicked.connect(self.add_drop)
        for w in [self.drop_item,self.drop_qty,self.drop_value,self.drop_shared,add_drop]: drop_row.addWidget(w)
        layout.addLayout(drop_row)
        layout.addWidget(QLabel("Farm drop envanteri — satış için bir drop satırı seçin"))
        self.drop_table = self._table(["Drop ID", "Item", "Toplam", "Satılan", "Kalan", "Tahmini birim değer"])
        layout.addWidget(self.drop_table)
        sale_row = QHBoxLayout()
        self.drop_sale_qty = QSpinBox(); self.drop_sale_qty.setRange(1, 1000000); self.drop_sale_qty.setValue(1)
        self.drop_sale_price = QLineEdit(); self.drop_sale_price.setPlaceholderText("Gerçekleşen birim satış fiyatı")
        self.drop_sale_fee = QLineEdit(); self.drop_sale_fee.setPlaceholderText("Kesinti (yoksa 0)")
        sell_drop = QPushButton("Seçili dropu sat"); sell_drop.clicked.connect(self.sell_farm_drop)
        for w in [self.drop_sale_qty, self.drop_sale_price, self.drop_sale_fee, sell_drop]: sale_row.addWidget(w)
        layout.addLayout(sale_row)
        layout.addWidget(QLabel("Seçili seansa gider ekle"))
        expense_row = QHBoxLayout()
        self.expense_category = QComboBox(); self.expense_category.addItems(["Genie","Genie Hammer","HP Pot","MP Pot","TS","Priest Kitap","Diğer"])
        self.expense_desc = QLineEdit(); self.expense_desc.setPlaceholderText("Açıklama")
        self.expense_qty = QLineEdit(); self.expense_qty.setPlaceholderText("Adet/süre")
        self.expense_unit = QLineEdit(); self.expense_unit.setPlaceholderText("Birim Coin")
        self.expense_shared = QCheckBox("Parti gideri"); self.expense_shared.setChecked(False)
        add_expense = QPushButton("Gider ekle"); add_expense.clicked.connect(self.add_expense)
        for w in [self.expense_category,self.expense_desc,self.expense_qty,self.expense_unit,self.expense_shared,add_expense]: expense_row.addWidget(w)
        layout.addLayout(expense_row)
        layout.addWidget(QLabel("Süreli gider (Genie vb.) — maliyet çakışan farm saatlerine dağıtılır"))
        timed_row = QHBoxLayout()
        self.timed_category = QComboBox(); self.timed_category.addItems(["Genie", "Genie Hammer", "Premium", "Diğer"])
        self.timed_cost = QLineEdit(); self.timed_cost.setPlaceholderText("Toplam maliyet (örn. 35m)")
        self.timed_hours = QSpinBox(); self.timed_hours.setRange(1, 720); self.timed_hours.setValue(24)
        self.timed_shared = QCheckBox("Parti gideri")
        add_timed = QPushButton("Süreli gideri kaydet"); add_timed.clicked.connect(self.add_timed_expense)
        for widget in [self.timed_category, self.timed_cost, self.timed_hours, self.timed_shared, add_timed]: timed_row.addWidget(widget)
        layout.addLayout(timed_row)
        self.timed_table = self._table(["Tür", "Açıklama", "Maliyet", "Süre", "Başlangıç", "Bitiş"])
        layout.addWidget(self.timed_table)
        self.tabs.addTab(page, "Farm")

    def _build_market(self):
        page = QWidget(); layout = QVBoxLayout(page)
        title = QLabel("Pazar ve Fiyat Takibi"); title.setStyleSheet("font-size:20pt;font-weight:700;")
        layout.addWidget(title)
        self.market_summary = QLabel()
        self.market_summary.setStyleSheet("background:#181E29;padding:12px;border:1px solid #263042;border-radius:7px;")
        layout.addWidget(self.market_summary)

        form = QFormLayout()
        self.market_character = QComboBox()
        self.market_item = QLineEdit(); self.market_item.setPlaceholderText("Örn. BUS, Iron Necklace")
        self.market_type = QComboBox(); self.market_type.addItem("Alış", "BUY"); self.market_type.addItem("Satış", "SELL")
        self.market_qty = QSpinBox(); self.market_qty.setRange(1, 1000000); self.market_qty.setValue(1)
        self.market_unit_price = QLineEdit(); self.market_unit_price.setPlaceholderText("Birim fiyat: 6,3m / 1gb")
        self.market_fee = QLineEdit(); self.market_fee.setPlaceholderText("Kesinti (yoksa 0)")
        self.market_note = QLineEdit(); self.market_note.setPlaceholderText("İşlem notu")
        form.addRow("Karakter", self.market_character)
        form.addRow("Ürün", self.market_item)
        form.addRow("İşlem", self.market_type)
        form.addRow("Adet", self.market_qty)
        form.addRow("Birim fiyat", self.market_unit_price)
        form.addRow("Kesinti toplamı", self.market_fee)
        form.addRow("Not", self.market_note)
        layout.addLayout(form)
        add_tx = QPushButton("Pazar işlemini kaydet"); add_tx.clicked.connect(self.add_market_transaction)
        layout.addWidget(add_tx)

        price_row = QHBoxLayout()
        self.price_item = QLineEdit(); self.price_item.setPlaceholderText("Fiyatı kaydedilecek ürün")
        self.price_type = QComboBox(); self.price_type.addItem("Alış fiyatı", "BUY"); self.price_type.addItem("Satış fiyatı", "SELL")
        self.price_value = QLineEdit(); self.price_value.setPlaceholderText("Görülen fiyat")
        add_price = QPushButton("Manuel fiyat kaydet"); add_price.clicked.connect(self.add_manual_price)
        for widget in (self.price_item,self.price_type,self.price_value,add_price): price_row.addWidget(widget)
        layout.addWidget(QLabel("Manuel pazar fiyatı"))
        layout.addLayout(price_row)
        layout.addWidget(QLabel("Son fiyat gözlemleri (manuel ve otomatik kaynaklar)"))
        self.price_table = self._table(["Ürün","Tür","Fiyat","Kaynak","Tarih"])
        layout.addWidget(self.price_table)
        layout.addWidget(QLabel("Pazar işlemleri"))
        self.market_table = self._table(["Tarih","Ürün","İşlem","Adet","Birim fiyat","Kesinti","Gerçekleşmiş kâr"])
        layout.addWidget(self.market_table)
        self.tabs.addTab(page, "Pazar")

    def _build_reports(self):
        page = QWidget(); layout = QVBoxLayout(page)
        title = QLabel("Finansal Raporlar"); title.setStyleSheet("font-size:20pt;font-weight:700;")
        layout.addWidget(title)
        filters = QHBoxLayout()
        self.report_server = QComboBox(); self.report_server.addItem("Tüm sunucular", None)
        refresh = QPushButton("Raporları yenile"); refresh.clicked.connect(self.refresh_reports)
        filters.addWidget(QLabel("Sunucu")); filters.addWidget(self.report_server); filters.addWidget(refresh)
        layout.addLayout(filters)
        layout.addWidget(QLabel("Slot kârlılığı"))
        self.slot_report_table = self._table(["Slot", "Seans", "Saat", "Toplam net", "Karakter neti", "Saatlik net"])
        layout.addWidget(self.slot_report_table)
        layout.addWidget(QLabel("Karakter kârlılığı"))
        self.character_report_table = self._table(["Karakter", "Seans", "Saat", "Toplam net", "Karakter neti", "Saatlik net"])
        layout.addWidget(self.character_report_table)
        layout.addWidget(QLabel("Seans bazında gerçekleşmiş performans"))
        self.farm_report_table = self._table(["Tarih", "Karakter", "Slot", "Saat", "Satış", "Gider", "Net", "Saatlik net", "Tahmini stok"])
        layout.addWidget(self.farm_report_table)
        if pg is not None:
            self.daily_plot = pg.PlotWidget(title="Günlük farm neti — seans başlangıç tarihine göre")
            self.daily_plot.showGrid(x=True, y=True, alpha=0.2)
            self.market_plot = pg.PlotWidget(title="Pazar gerçekleşmiş kârı — işlem tarihine göre")
            self.market_plot.showGrid(x=True, y=True, alpha=0.2)
            layout.addWidget(self.daily_plot, 1); layout.addWidget(self.market_plot, 1)
        else:
            self.daily_plot = None; self.market_plot = None
            note = QLabel("Grafikler için PyQtGraph kurulmalıdır. Tablo raporları kullanılabilir.")
            note.setObjectName("muted"); layout.addWidget(note)
        self.tabs.addTab(page, "Raporlar")

    def _build_backup(self):
        page = QWidget(); layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Yedekleme ve Geri Yükleme"))
        exp = QPushButton("JSON yedeği dışa aktar"); exp.clicked.connect(self.backup_export)
        imp = QPushButton("JSON yedeğini geri yükle"); imp.clicked.connect(self.backup_import)
        layout.addWidget(exp); layout.addWidget(imp); layout.addStretch()
        self.tabs.addTab(page, "Yedekleme")

    def refresh_all(self):
        self.refresh_servers()
        self.refresh_characters()
        self.refresh_sessions()
        self.refresh_dashboard()
        if hasattr(self, "report_server"):
            self.refresh_report_servers()
            self.refresh_reports()
        if hasattr(self, "price_table"):
            self.refresh_market()

    def refresh_servers(self):
        self.char_server.clear()
        for row in self.db.query("SELECT id,name FROM servers ORDER BY name"):
            self.char_server.addItem(row["name"], row["id"])

    def refresh_characters(self):
        self.character_table.setRowCount(0)
        self.farm_character.clear()
        if hasattr(self, "market_character"):
            self.market_character.clear()
        rows = self.db.query("SELECT c.id,c.name,c.class_name,s.name AS server FROM characters c JOIN servers s ON s.id=c.server_id ORDER BY s.name,c.name")
        for row in rows:
            self._append(self.character_table,[row["id"],row["server"],row["name"],row["class_name"]])
            self.farm_character.addItem(f'{row["name"]} ({row["server"]})',row["id"])
            if hasattr(self, "market_character"):
                self.market_character.addItem(f'{row["name"]} ({row["server"]})',row["id"])

    def refresh_sessions(self):
        self.farm_table.setRowCount(0)
        rows = self.db.query("SELECT fs.*,c.name AS character FROM farm_sessions fs JOIN characters c ON c.id=fs.character_id ORDER BY fs.id DESC")
        for row in rows:
            with self.db.connect() as conn:
                summary = session_summary(conn,row["id"])
            self._append(self.farm_table,[row["id"],row["character"],row["slot_name"],row["started_at"],row["ended_at"] or "—",row["status"],format_coin(summary["estimated_stock"],"M"),format_coin(summary["realized_net_session_attribution"],"M"),format_coin(summary["self_realized_net"],"M")])
        self.refresh_farm_drops()
        if hasattr(self, "timed_table"):
            self.timed_table.setRowCount(0)
            for r in self.db.query("SELECT * FROM timed_expenses ORDER BY id DESC LIMIT 100"):
                self._append(self.timed_table, [r["category"], r["description"], format_coin(r["total_cost_coin"]), f'{r["duration_minutes"] // 60} saat', r["starts_at"], r["ends_at"]])

    def refresh_farm_drops(self):
        if not hasattr(self, "drop_table"):
            return
        self.drop_table.setRowCount(0)
        rows = self.db.query(
            """SELECT d.id,d.item_name,d.quantity,d.estimated_unit_coin,
                      COALESCE(SUM(s.quantity),0) AS sold
               FROM farm_drops d LEFT JOIN farm_drop_sales s ON s.drop_id=d.id
               GROUP BY d.id ORDER BY d.id DESC LIMIT 300"""
        )
        for r in rows:
            remaining = int(r["quantity"])-int(r["sold"])
            self._append(self.drop_table,[r["id"],r["item_name"],r["quantity"],r["sold"],remaining,format_coin(r["estimated_unit_coin"])])

    def refresh_dashboard(self):
        with self.db.connect() as conn:
            rows = conn.execute("SELECT id FROM farm_sessions").fetchall()
            totals = [session_summary(conn,r["id"]) for r in rows]
        realized = sum(x["realized_net_session_attribution"] for x in totals)
        estimated = sum(x["estimated_stock"] for x in totals)
        self.kpi.setText(
            f"Gerçekleşmiş net (seans atfı): <span style='color:#22C55E'>{format_coin(realized,'GB')}</span>　"
            f"Karakter payı net: <span style='color:#38BDF8'>{format_coin(sum(x['self_realized_net'] for x in totals),'GB')}</span>　"
            f"Tahmini satılmamış drop: <span style='color:#F59E0B'>{format_coin(estimated,'GB')}</span>　"
            f"Farm seansı: {len(totals)}"
        )
        self.session_table.setRowCount(0)
        rows = self.db.query("SELECT fs.id,s.name AS server,c.name AS character,fs.slot_name,fs.started_at,fs.status FROM farm_sessions fs JOIN servers s ON s.id=fs.server_id JOIN characters c ON c.id=fs.character_id ORDER BY fs.id DESC LIMIT 12")
        for r in rows:
            self._append(self.session_table,[r["id"],r["server"],r["character"],r["slot_name"],r["started_at"],r["status"]])

    def refresh_report_servers(self):
        current = self.report_server.currentData()
        self.report_server.blockSignals(True)
        self.report_server.clear(); self.report_server.addItem("Tüm sunucular", None)
        for row in self.db.query("SELECT id,name FROM servers ORDER BY name"):
            self.report_server.addItem(row["name"], int(row["id"]))
        index = self.report_server.findData(current)
        self.report_server.setCurrentIndex(index if index >= 0 else 0)
        self.report_server.blockSignals(False)

    def refresh_reports(self):
        if not hasattr(self, "slot_report_table"):
            return
        server_id = self.report_server.currentData()
        slots = slot_profitability(self.db, server_id=server_id)
        chars = character_profitability(self.db, server_id=server_id)
        farms = farm_report_rows(self.db, server_id=server_id)
        for table in (self.slot_report_table, self.character_report_table, self.farm_report_table):
            table.setRowCount(0)
        for row in slots:
            self._append(self.slot_report_table, [row["slot_name"], row["sessions"], f'{row["hours"]:.2f}',
                format_coin(row["net"]), format_coin(row["self_net"]), format_coin(round(row["hourly_net"]))])
        for row in chars:
            self._append(self.character_report_table, [row["character_name"], row["sessions"], f'{row["hours"]:.2f}',
                format_coin(row["net_coin"]), format_coin(row["self_net_coin"]), format_coin(round(row["hourly_net_coin"]))])
        for row in reversed(farms[-250:]):
            self._append(self.farm_report_table, [row["started_at"], row["character_name"], row["slot_name"],
                f'{row["hours"]:.2f}', format_coin(row["sales_coin"]), format_coin(row["expenses_coin"]),
                format_coin(row["net_coin"]), format_coin(round(row["hourly_net_coin"])),
                format_coin(row["estimated_stock_coin"])])
        if self.daily_plot is not None:
            daily = daily_farm_trend(self.db, server_id=server_id)
            self.daily_plot.clear()
            if daily:
                self.daily_plot.plot(list(range(len(daily))), [x["net_coin"] for x in daily], pen=pg.mkPen(width=2),
                                     symbol="o", symbolSize=6)
                self.daily_plot.getAxis("bottom").setTicks([[(i, x["date"]) for i, x in enumerate(daily)]])
            market = market_profit_by_day(self.db, server_id=server_id)
            self.market_plot.clear()
            if market:
                self.market_plot.plot(list(range(len(market))), [x["profit_coin"] for x in market], pen=pg.mkPen(width=2),
                                      symbol="o", symbolSize=6)
                self.market_plot.getAxis("bottom").setTicks([[(i, x["date"]) for i, x in enumerate(market)]])

    def _selected_market_server(self):
        cid = self.market_character.currentData()
        if cid is None:
            raise ValueError("Önce karakter oluşturun ve seçin.")
        row = self.db.query("SELECT server_id FROM characters WHERE id=?", (cid,))[0]
        return int(row["server_id"]), int(cid)

    def add_market_transaction(self):
        try:
            server_id, character_id = self._selected_market_server()
            item = self.market_item.text().strip()
            if not item: raise ValueError("Ürün adı girin.")
            unit = parse_coin(self.market_unit_price.text())
            fee = parse_coin(self.market_fee.text() or "0")
            result = record_market_transaction(
                self.db, server_id=server_id, character_id=character_id,
                item_name=item, transaction_type=self.market_type.currentData(),
                quantity=self.market_qty.value(), unit_price_coin=unit,
                fee_coin=fee, note=self.market_note.text().strip()
            )
            self.market_item.clear(); self.market_unit_price.clear(); self.market_fee.clear(); self.market_note.clear()
            if self.market_type.currentData() == "SELL":
                self.info(f"Satış kaydedildi. Gerçekleşmiş kâr: {format_coin(result['realized_profit_coin'])}")
            else:
                self.info("Alış kaydedildi ve stok maliyeti güncellendi.")
            self.refresh_all()
        except Exception as exc:
            self.error(str(exc))

    def add_manual_price(self):
        try:
            server_id, _ = self._selected_market_server()
            item = self.price_item.text().strip()
            if not item: raise ValueError("Ürün adı girin.")
            value = parse_coin(self.price_value.text())
            record_price(self.db, server_id, item, self.price_type.currentData(), value, "MANUAL")
            self.price_item.clear(); self.price_value.clear()
            self.refresh_market()
        except Exception as exc:
            self.error(str(exc))

    def refresh_market(self):
        try:
            server_id, _ = self._selected_market_server()
        except Exception:
            self.market_summary.setText("Pazar takibi için önce bir karakter oluşturun.")
            self.price_table.setRowCount(0); self.market_table.setRowCount(0)
            return
        summary = get_market_summary(self.db, server_id)
        self.market_summary.setText(
            f"Gerçekleşmiş pazar kârı: <span style='color:#22C55E'>{format_coin(summary['profit'],'GB')}</span>　"
            f"Toplam alış: {format_coin(summary['purchases'],'GB')}　"
            f"Net satış tahsilatı: {format_coin(summary['sales'],'GB')}"
        )
        self.price_table.setRowCount(0)
        for r in latest_prices(self.db, server_id):
            self._append(self.price_table,[r["name"],"Alış" if r["price_type"]=="BUY" else "Satış",
                format_coin(r["price_coin"]), "Manuel" if r["source"]=="MANUAL" else "Otomatik",r["observed_at"]])
        self.market_table.setRowCount(0)
        rows = self.db.query(
            """SELECT mt.*,i.name FROM market_transactions mt JOIN items i ON i.id=mt.item_id
               WHERE mt.server_id=? ORDER BY mt.occurred_at DESC,mt.id DESC LIMIT 100""",(server_id,)
        )
        for r in rows:
            self._append(self.market_table,[r["occurred_at"],r["name"],
                "Alış" if r["transaction_type"]=="BUY" else "Satış",r["quantity"],
                format_coin(r["unit_price_coin"]),format_coin(r["fee_coin"]),
                format_coin(r["realized_profit_coin"])])

    def _append(self, table, values):
        row = table.rowCount(); table.insertRow(row)
        for col,value in enumerate(values):
            item = QTableWidgetItem(str(value))
            item.setTextAlignment(Qt.AlignVCenter | (Qt.AlignRight if isinstance(value,(int,float)) else Qt.AlignLeft))
            table.setItem(row,col,item)

    def add_server(self):
        name = self.server_name.text().strip()
        if not name: return self.error("Sunucu adı girin.")
        try:
            self.db.execute("INSERT INTO servers(name,game_type) VALUES (?, 'USKO')",(name,))
            self.server_name.clear(); self.refresh_all()
        except Exception as exc: self.error(str(exc))

    def add_character(self):
        if self.char_server.currentData() is None: return self.error("Önce sunucu ekleyin.")
        name = self.char_name.text().strip()
        if not name: return self.error("Karakter adı girin.")
        try:
            self.db.execute("INSERT INTO characters(server_id,name,class_name) VALUES (?,?,?)",(self.char_server.currentData(),name,self.char_class.currentText()))
            self.char_name.clear(); self.refresh_all()
        except Exception as exc: self.error(str(exc))

    def start_session(self):
        if self.farm_character.currentData() is None: return self.error("Önce karakter oluşturun.")
        slot = self.slot.text().strip()
        if not slot: return self.error("Slot adı girin.")
        character_id = self.farm_character.currentData()
        character = self.db.query("SELECT server_id FROM characters WHERE id=?",(character_id,))[0]
        try:
            other_names = [name.strip() for name in self.party_names.text().split(",") if name.strip()]
            if len(other_names) + 1 != self.party_size.value():
                raise ValueError("Parti kişi sayısı ile girilen üye sayısı uyuşmuyor. Kendi karakteriniz dahil tüm üyeleri girin.")
            with self.db.transaction() as conn:
                cursor = conn.execute("INSERT INTO farm_sessions(server_id,character_id,slot_name,started_at,party_size,notes) VALUES (?,?,?,?,?,?)",
                    (character["server_id"],character_id,slot,datetime.now().astimezone().isoformat(timespec="seconds"),self.party_size.value(),self.notes.text().strip()))
                members = [{"member_name": self.farm_character.currentText().split(" (")[0], "share_weight": 1, "is_self": True}]
                members.extend({"member_name": name, "share_weight": 1, "is_self": False} for name in other_names)
                set_party_members(conn, cursor.lastrowid, members)
            self.party_names.clear()
            self.refresh_all()
        except Exception as exc: self.error(str(exc))

    def _selected_session(self):
        row = self.farm_table.currentRow()
        if row < 0: raise ValueError("Önce farm tablosundan bir seans seçin.")
        return int(self.farm_table.item(row,0).text())

    def end_session(self):
        try:
            sid = self._selected_session()
            self.db.execute("UPDATE farm_sessions SET ended_at=?,status='closed' WHERE id=? AND status='open'",
                (datetime.now().astimezone().isoformat(timespec="seconds"),sid))
            self.refresh_all()
        except Exception as exc: self.error(str(exc))

    def add_drop(self):
        try:
            sid = self._selected_session()
            name = self.drop_item.text().strip()
            if not name: raise ValueError("Item adı girin.")
            qty = self.drop_qty.value()
            value = parse_coin(self.drop_value.text())
            with self.db.transaction() as conn:
                drop_id = conn.execute(
                    "INSERT INTO farm_drops(session_id,item_name,quantity,estimated_unit_coin,is_shared) VALUES (?,?,?,?,?)",
                    (sid,name,qty,value,int(self.drop_shared.isChecked())),
                ).lastrowid
                session = conn.execute("SELECT server_id,character_id FROM farm_sessions WHERE id=?", (sid,)).fetchone()
                from app.services.market import ensure_item
                item_id = ensure_item(conn, name)
                conn.execute(
                    """INSERT INTO inventory_lots
                       (server_id,character_id,item_id,source_type,source_id,quantity_remaining,
                        unit_cost_coin,estimated_unit_value_coin,acquired_at)
                       VALUES (?,?,?,'FARM',?,?,0,?,?)""",
                    (session["server_id"],session["character_id"],item_id,drop_id,qty,value,
                     datetime.now().astimezone().isoformat(timespec="seconds")),
                )
            self.drop_item.clear(); self.drop_value.clear(); self.drop_shared.setChecked(True); self.refresh_all()
        except Exception as exc: self.error(str(exc))

    def sell_farm_drop(self):
        try:
            row = self.drop_table.currentRow()
            if row < 0:
                raise ValueError("Önce farm drop envanterinden bir satır seçin.")
            drop_id = int(self.drop_table.item(row, 0).text())
            quantity = self.drop_sale_qty.value()
            unit_price = parse_coin(self.drop_sale_price.text())
            fee = parse_coin(self.drop_sale_fee.text() or "0")
            result = record_farm_drop_sale(self.db, drop_id, quantity, unit_price, fee)
            self.drop_sale_price.clear(); self.drop_sale_fee.clear()
            self.info(
                f"Farm drop satışı kaydedildi. Net tahsilat: {format_coin(result['net_coin'])}. "
                f"Kalan miktar: {result['remaining_quantity']}"
            )
            self.refresh_all()
        except Exception as exc:
            self.error(str(exc))

    def add_expense(self):
        try:
            sid = self._selected_session()
            category = self.expense_category.currentText()
            qty = float(self.expense_qty.text().replace(",","."))
            if qty <= 0: raise ValueError("Adet/süre sıfırdan büyük olmalı.")
            unit = parse_coin(self.expense_unit.text())
            total = round(qty * unit)
            self.db.execute("INSERT INTO farm_expenses(session_id,category,description,quantity,unit_cost_coin,total_cost_coin,is_shared) VALUES (?,?,?,?,?,?,?)",
                (sid,category,self.expense_desc.text().strip(),qty,unit,total,int(self.expense_shared.isChecked())))
            self.expense_desc.clear(); self.expense_qty.clear(); self.expense_unit.clear(); self.expense_shared.setChecked(False); self.refresh_all()
        except Exception as exc: self.error(str(exc))

    def add_timed_expense(self):
        try:
            if self.farm_character.currentData() is None:
                raise ValueError("Önce karakter oluşturun ve seçin.")
            character_id = int(self.farm_character.currentData())
            server_id = int(self.db.query("SELECT server_id FROM characters WHERE id=?", (character_id,))[0]["server_id"])
            create_timed_expense(
                self.db, server_id=server_id, character_id=character_id,
                category=self.timed_category.currentText(), description="Süreli kullanım gideri",
                total_cost_coin=parse_coin(self.timed_cost.text()),
                duration_minutes=self.timed_hours.value() * 60,
                is_shared=self.timed_shared.isChecked(),
            )
            self.timed_cost.clear()
            self.refresh_sessions()
            self.info("Süreli gider kaydedildi. Çakışan farm seanslarına kullanım süresine göre dağıtılacak.")
        except Exception as exc:
            self.error(str(exc))

    def backup_export(self):
        path,_ = QFileDialog.getSaveFileName(self,"JSON yedeği kaydet","komanager-backup.json","JSON (*.json)")
        if path:
            try: export_json(path); self.info("Yedek başarıyla oluşturuldu.")
            except Exception as exc: self.error(str(exc))

    def backup_import(self):
        path,_ = QFileDialog.getOpenFileName(self,"JSON yedeği seç","","JSON (*.json)")
        if path and QMessageBox.question(self,"Onay","Mevcut veriler yedekteki verilerle değiştirilecek. Devam edilsin mi?") == QMessageBox.Yes:
            try: import_json(path); self.db.initialize(); self.refresh_all(); self.info("Yedek geri yüklendi.")
            except Exception as exc: self.error(str(exc))
