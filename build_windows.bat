@echo off
setlocal EnableExtensions
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo HATA: Python Launcher bulunamadi. Python 3.11 x64 kurun.
  exit /b 1
)
py -3.11 -c "import sys; assert sys.maxsize > 2**32" >nul 2>nul
if errorlevel 1 (
  echo HATA: Python 3.11 x64 gerekli.
  exit /b 1
)

py -3.11 -m pip install --upgrade pip
if errorlevel 1 exit /b 1
py -3.11 -m pip install -r requirements.txt pyinstaller
if errorlevel 1 exit /b 1

if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

py -3.11 -m PyInstaller --noconfirm --clean --windowed --onedir ^
  --name KOManager ^
  --icon "app\resources\ko_manager.ico" ^
  --add-data "app\resources\ko_manager.ico;app\resources" ^
  --collect-all PySide6 ^
  --collect-all pyqtgraph ^
  --collect-all packaging ^
  main.py
if errorlevel 1 (
  echo HATA: KOManager derlemesi basarisiz.
  exit /b 1
)

py -3.11 -m PyInstaller --noconfirm --clean --onefile --console ^
  --name updater ^
  --distpath "dist\KOManager" ^
  --workpath "build\updater" ^
  --collect-all packaging ^
  updater.py
if errorlevel 1 (
  echo HATA: updater.exe derlemesi basarisiz.
  exit /b 1
)

if not exist "dist\KOManager\KOManager.exe" exit /b 1
if not exist "dist\KOManager\updater.exe" exit /b 1

echo.
echo BASARILI: dist\KOManager\KOManager.exe ve updater.exe
 echo Dagitim klasorunun tamamini ZIP yapin. portable.mode eklemeyin.
 echo Guncelleme paketinde updater.exe ve kullanici verileri korunur.
exit /b 0
