import os
import sys
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config import APP_NAME, APP_VERSION, ensure_user_dirs, resource_path
from app.database.db import Database
from app.ui.main_window import MainWindow, DARK_QSS


def main():
    # Kullanıcı verileri uygulama kurulum klasöründen ayrı tutulur.
    ensure_user_dirs()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("KOManager")
    app.setWindowIcon(QIcon(str(resource_path("app/resources/ko_manager.ico"))))
    app.setStyleSheet(DARK_QSS)
    try:
        db = Database()
        window = MainWindow(db)
        window.setWindowIcon(app.windowIcon())
        window.show()
        # Güncelleme sonrası health handshake: DB ve ana pencere sorunsuz açıldı.
        health_file = os.environ.get("KOMANAGER_UPDATE_HEALTH_FILE")
        if health_file:
            from pathlib import Path
            marker = Path(health_file)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("ok", encoding="utf-8")
    except Exception as exc:
        QMessageBox.critical(None, "KO Manager başlatılamadı", f"Uygulama başlatılırken hata oluştu:\n{exc}")
        return 1
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
