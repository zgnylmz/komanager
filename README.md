# KO Manager — Türkçe Geliştirme Sürümü v0.4.4

**Ürün kararları:** USKO, tamamen Türkçe arayüz, manuel + otomatik fiyat kaynağı mimarisi, portable Windows EXE, farm dropu için hem seans hem satış dönemi raporlama.

## Teknoloji
- Python 3.11/3.12 x64
- PySide6 masaüstü arayüzü
- SQLite (`PRAGMA foreign_keys=ON`, WAL)
- PyQtGraph bağımlılığı (grafik ekranları sonraki iterasyonda)
- PyInstaller portable EXE

## Çalıştırma
```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## İlk sürümde
- Sunucu/karakter yönetimi
- Farm seansı, drop ve gider kaydı
- Parti üyelerini seans başlangıcında kaydetme; karakter payı ve diğer üyelerin payını ağırlığa göre hesaplama
- Drop gelirlerinde paylaşılan / kişisel ayrımı; giderlerde parti gideri / kişisel gider ayrımı
- Genel seans neti ile karaktere düşen net payı ayrı gösterme
- Farm drop envanteri, kısmi satış ve satış gelirinin kaynak farm seansına atfedilmesi
- Pazar ekranından farm kaynaklı stok satıldığında da kaynak seans satış raporunun güncellenmesi
- Coin kısayolları: `6,3m`, `6.3m`, `1,45gb`, `1.45gb`, `250k`, `6300000`
- Pazar alış/satış işlemleri
- Alışta stok lotu, satışta ağırlıklı ortalama maliyet (WAC) ve gerçekleşmiş kâr
- Manuel alış/satış fiyat gözlemi kaydı
- Otomatik fiyat kaynaklarını eklemek için `AUTOMATIC` veri modeli ve servis katmanı
- Süreli gider kaydı (Genie vb.); maliyetin farm seansıyla çakışan zaman aralığına göre otomatik dağıtılması
- Süreli giderlerin parti gideri veya kişisel gider olarak işaretlenmesi
- JSON yedekleme/geri yükleme (süreli giderler dahil)
- Tüm kullanıcıya dönük ekran ve mesajlar Türkçe

## Otomatik fiyat kaynağı
Bu sürümde gerçek bir Knight Online fiyat API'si varsayılmamıştır. Otomatik fiyatlar için kaynak adaptörü mimarisi hazırdır; kullanılacak sağlayıcı, erişim izni ve yanıt şeması doğrulandıktan sonra bağlanacaktır. Şu an manuel fiyat girişi tam çalışır. Kaynak olmadan otomatik fiyat uydurulmaz.

## Dropun iki dönemli raporlanması
`farm_drop_sales` tablosu kısmi satışları ve satış tarihini tutar. Satış tutarı hem kaynak farm seansına hem satış tarihine göre raporlanabilir. Bu iki görünüm alternatif raporlama boyutlarıdır; genel toplamda iki kez sayılmaz.

## Coin birimleri
Veritabanında tüm parasal alanlar tam sayı Coin (Noah) tutulur. `1k=1.000`, `1m=1.000.000`, `1gb=100.000.000`.

## Windows dağıtımı (onedir)

Windows 10/11 x64 ve Python 3.11 x64 üzerinde `build_windows.bat` çalıştırılır.
Çıktı `dist/KOManager/KOManager.exe` olur; dağıtımda klasörün tamamı ZIP yapılır.
Uygulama simgesi `app/resources/ko_manager.ico` dosyasından alınır.

Varsayılan kullanıcı verileri `%LOCALAPPDATA%\KOManager` altında tutulur:
`data/`, `backups/`, `logs/`, `config/`, `staging/` ve `rollback/`.
Dağıtım klasörünün kökünde `portable.mode` bulunursa veriler uygulama yanındaki
`UserData/` klasörüne yönlendirilir. Mod değiştirmek verileri otomatik taşımaz.

SQLite yedekleri SQLite Backup API ile alınır; WAL içindeki commit edilmiş veriler
anlık görüntüye dahil edilir. Mevcut veritabanında şema geçişi gerekiyorsa migration
öncesinde otomatik güvenlik yedeği alınır; yedek alınamazsa migration başlatılmaz.

Ayrı güncelleyici, GitHub Releases manifesti, SHA-256 doğrulaması ve uygulama dosyası
rollback mekanizması v0.4.2 ile eklendi; v0.4.4 ile korunan dosyalar staging aşamasında da
dışarıda bırakılır, downgrade reddedilir ve yeni uygulama başlangıç sağlık işareti vermezse
eski sürüme geri dönülür.

## Finansal kapsam notu
Pazar WAC hesabı, manuel fiyat geçmişi, farm drop satış akışı ve ağırlıklı parti paylaşımı bu geliştirme sürümünde mevcuttur. Süreli gider amortismanı v0.3.0 ile eklendi: kayıtlı maliyet, satın alma başlangıç/bitiş aralığı ve farm seansının çakışan süresi oranında seanslara dağıtılır. Farm yapılmayan zaman seans gideri oluşturmaz. Otomatik fiyat sağlayıcı bağlantısı, kapsamlı grafik raporları, Windows üzerinde GUI testi ve portable EXE doğrulaması henüz tamamlanmamıştır.

## v0.4.0 — Finansal raporlar

Dağıtım altyapısı güncellemesi: v0.4.1.
- Slot bazında seans adedi, toplam süre, toplam net ve saatlik net karşılaştırması.
- Karakter bazında seans, süre, seans neti, karakter payı ve saatlik net raporu.
- Seans bazında satış, gider, gerçekleşmiş net ve tahmini satılmamış stok tablosu.
- Günlük farm neti grafiği (seans başlangıç gününe göre).
- Günlük pazar gerçekleşmiş kârı grafiği (pazar işlem tarihine göre).
- Grafikler PyQtGraph ile çizilir; bağımlılık kurulu değilse tablo raporları çalışır ve uyarı gösterilir.

**Raporlama ayrımı:** Farm raporu, farm drop satışını kaynağı olan farm seansına atfeder. Pazar raporu ise pazar işlemindeki WAC gerçekleşmiş kârını gösterir. Bu iki rapor farklı analiz görünümleridir; rakamları toplayarak tek bir toplam net olarak yorumlamayın. Satılmamış drop değeri gerçekleşmiş gelire dahil edilmez.

## v0.4.2 — Güvenli güncelleme altyapısı

- `updater.exe` ana uygulamadan bağımsız paketlenir; güncelleme sırasında kendi dosyası kilitli kalacağı için paket kurulumunda korunur.
- Yardım menüsündeki **Güncellemeleri denetle** komutu HTTPS manifestini kontrol eder. Manifest URL'si `KOMANAGER_UPDATE_MANIFEST_URL` ortam değişkeninden verilir.
- Manifest şeması `version.json.example` dosyasında gösterilmiştir. `schema_version`, `version`, `asset.url`, `asset.sha256` ve `asset.size` zorunludur.
- Güncelleyici önce paketi staging alanına indirir, boyutu ve SHA-256 değerini doğrular, ZIP içindeki yol taşmalarını ve sembolik bağlantıları reddeder.
- Uygulama kapandıktan sonra SQLite Backup API ile güncelleme öncesi yedek alır. Ardından `KOManager.exe` ve `_internal` dosyalarını rollback alanına taşır ve yeni sürümü kurar.
- `updater.exe`, `portable.mode` ve `UserData` güncelleme arşivinden çıkarılır/kurulumda korunur. Böylece kullanıcı verisi ve çalışan güncelleyici üzerine yazılmaz.
- Kurulum veya yeni uygulamayı başlatma başarısız olursa eski uygulama dosyaları geri yüklenir.

### Windows derleme ve GitHub Releases hazırlığı

```powershell
py -3.11 -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt pyinstaller
build_windows.bat
python package_release.py --version 0.4.2 --download-url "https://github.com/ORG/REPO/releases/download/v0.4.2/KOManager-windows-x64-v0.4.2.zip"
```

`release/KOManager-windows-x64-v0.4.2.zip` dosyasını GitHub Release'e yükleyin. `release/version.json` içeriğini de güncelleme manifesti olarak yayınlayın ve `KOMANAGER_UPDATE_MANIFEST_URL` değişkenini GitHub'daki ham manifest HTTPS adresine ayarlayın. Manifestin SHA-256 ve boyut alanları paketleme betiği tarafından hesaplanır.

**Güven sınırı:** HTTPS ve SHA-256 indirme bütünlüğünü doğrular; GitHub hesabının/deponun ele geçirilmesine karşı yayıncı kimliği sağlamaz. İmzalı manifest/kod imzalama sonraki güvenlik katmanıdır. Bu sürümde güncelleyici ayrı EXE olarak kalır; kendisini otomatik güncellemez.


## v0.4.4 — Güncelleme başlangıç doğrulaması

- ZIP içindeki `updater.exe`, `portable.mode` ve `UserData` staging alanına dahi çıkarılmaz.
- ZIP özel dosya türleri reddedilir.
- Güncelleyici, manifest sürümünün mevcut sürümden yüksek olmasını zorunlu tutar.
- Yeni sürüm açıldığında veritabanı ve ana pencere kurulumu başarılıysa health marker üretir.
- 45 saniye içinde marker oluşmazsa yeni süreç sonlandırılır ve önceki uygulama dosyaları geri yüklenir.
- Bu sağlık işareti temel başlatma kontrolüdür; uzun süreli kararlılık veya yayıncı imzası kanıtı değildir.

## Windows GitHub Actions ile sürüm yayınlama

`v0.4.4` gibi bir Git etiketi gönderildiğinde `.github/workflows/windows-release.yml`
Windows üzerinde testleri çalıştırır, `onedir` EXE paketini derler, ZIP ve
`version.json` üretir, ardından ikisini GitHub Releases varlığı olarak yayımlar.

```powershell
git tag v0.4.4
git push origin v0.4.4
```

Depoda Actions izinleri açık olmalı ve workflow için `contents: write` izni
verilmelidir. `verify_release.py`, yayın öncesinde ZIP içeriğini, sürümünü,
boyutunu ve SHA-256 değerini denetler. Bu doğrulama paket bütünlüğünü sağlar;
yayıncı kimliğini kanıtlayan kriptografik manifest imzasının yerine geçmez.


## v0.4.4 — Windows yayın otomasyonu

- GitHub Actions Windows derleme ve test workflow’u eklendi.
- Yayın ZIP’i ve manifesti için çevrimdışı doğrulama aracı eklendi.
- Yayın paketi kullanıcı verisi, portable.mode, staging ve rollback içeriği taşıyamaz.
