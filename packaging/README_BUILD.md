# Windows onedir derleme

- Windows 10/11 x64
- Python 3.11 x64
- `py -3.11 -m venv .venv`
- `.venv\\Scripts\\activate`
- `build_windows.bat`

Çıktı: `dist/KOManager/KOManager.exe` ve PyInstaller bağımlılık klasörleri.
Dağıtımda `dist/KOManager` klasörünün tamamı ZIP yapılır; yalnızca EXE kopyalanmaz.

Varsayılan kullanıcı verisi `%LOCALAPPDATA%\\KOManager` altındadır. Gerçek portable
çalışma için dağıtım klasörünün köküne boş `portable.mode` dosyası eklenir; bu modda
veriler `KOManager.exe` ile aynı klasördeki `UserData` altında tutulur. `portable.mode`
eklemek veya kaldırmak mevcut verileri otomatik taşımaz. Mod değiştirirken önce uygulamayı
kapatıp `data`, `backups`, `logs` ve `config` içeriğini hedef veri dizinine elle kopyalayın.

Güncelleyici henüz bu pakete dahil değildir. Bu derleme yalnızca uygulamanın onedir
paketleme ve veri yolu temelini oluşturur.
