"""Derlenmiş onedir klasöründen GitHub Releases ZIP ve version.json üretir."""
import argparse, hashlib, json, zipfile
from pathlib import Path
from datetime import datetime, timezone


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dist', default='dist/KOManager')
    ap.add_argument('--version', required=True)
    ap.add_argument('--download-url', required=True)
    ap.add_argument('--output', default='release')
    args = ap.parse_args()
    dist, out = Path(args.dist), Path(args.output)
    if not (dist / 'KOManager.exe').is_file() or not (dist / 'updater.exe').is_file():
        raise SystemExit('KOManager.exe veya updater.exe bulunamadı; önce build_windows.bat çalıştırın.')
    out.mkdir(parents=True, exist_ok=True)
    archive = out / f'KOManager-windows-x64-v{args.version}.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for file in sorted(dist.rglob('*')):
            if not file.is_file():
                continue
            rel = file.relative_to(dist)
            if rel.parts[0].lower() in {'userdata', 'staging', 'rollback'} or file.name.lower() == 'portable.mode':
                continue
            zf.write(file, rel.as_posix())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest = {
        'schema_version': 1,
        'version': args.version,
        'released_at': datetime.now(timezone.utc).isoformat(),
        'asset': {'url': args.download_url, 'sha256': digest, 'size': archive.stat().st_size},
        'notes': []
    }
    (out / 'version.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Paket: {archive}')
    print(f'SHA-256: {digest}')
    print(f'Manifest: {out / "version.json"}')

if __name__ == '__main__':
    main()
