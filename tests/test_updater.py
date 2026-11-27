import hashlib, json, tempfile, unittest, zipfile
from pathlib import Path
from updater import safe_extract, sha256_file, install_transactionally, backup_database
from app.services.update_client import validate_manifest, update_available
import sqlite3

class UpdaterTests(unittest.TestCase):
    def test_manifest_validation(self):
        m={'schema_version':1,'version':'1.2.0','asset':{'url':'https://example.com/a.zip','sha256':'a'*64,'size':10}}
        validate_manifest(m)
        self.assertTrue(update_available(m,'1.1.9'))
        self.assertFalse(update_available(m,'1.2.0'))

    def test_manifest_rejects_http(self):
        m={'schema_version':1,'version':'1.2.0','asset':{'url':'http://example.com/a.zip','sha256':'a'*64,'size':10}}
        with self.assertRaises(ValueError): validate_manifest(m)

    def test_safe_extract_and_path_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); z=root/'ok.zip'; dest=root/'out'; dest.mkdir()
            with zipfile.ZipFile(z,'w') as f: f.writestr('KOManager.exe','new')
            safe_extract(z,dest)
            self.assertEqual((dest/'KOManager.exe').read_text(),'new')
            bad=root/'bad.zip'
            with zipfile.ZipFile(bad,'w') as f: f.writestr('../escape.txt','bad')
            with self.assertRaises(ValueError): safe_extract(bad,dest)

    def test_hash_and_install_transaction(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); inst=root/'install'; data=root/'data'; stage=root/'stage'
            inst.mkdir(); data.mkdir(); stage.mkdir()
            (inst/'KOManager.exe').write_text('old')
            (inst/'updater.exe').write_text('stable-updater')
            (inst/'portable.mode').write_text('')
            (stage/'KOManager.exe').write_text('new')
            (stage/'_internal').mkdir(); (stage/'_internal'/'x').write_text('x')
            rb=install_transactionally(inst,data,stage,'1.0.0')
            self.assertEqual((inst/'KOManager.exe').read_text(),'new')
            self.assertEqual((inst/'updater.exe').read_text(),'stable-updater')
            self.assertTrue((inst/'portable.mode').exists())
            self.assertEqual((rb/'KOManager.exe').read_text(),'old')

    def test_failed_install_restores_old_files(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); inst=root/'install'; data=root/'data'; stage=root/'stage'
            inst.mkdir(); data.mkdir(); stage.mkdir()
            (inst/'KOManager.exe').write_text('old-exe')
            (inst/'_internal').mkdir(); (inst/'_internal'/'old.dat').write_text('old-data')
            # Yeni pakette uygulama EXE'si bulunmadığından kurulum başarısız olmalı.
            (stage/'broken.txt').write_text('broken')
            with self.assertRaises(RuntimeError):
                install_transactionally(inst,data,stage,'9.9.9')
            self.assertEqual((inst/'KOManager.exe').read_text(),'old-exe')
            self.assertEqual((inst/'_internal'/'old.dat').read_text(),'old-data')
            self.assertFalse((inst/'broken.txt').exists())

    def test_database_backup(self):
        with tempfile.TemporaryDirectory() as td:
            data=Path(td); (data/'data').mkdir()
            db=data/'data'/'komanager.sqlite3'
            c=sqlite3.connect(db); c.execute('create table t(x)'); c.execute('insert into t values(7)'); c.commit(); c.close()
            backup=backup_database(data)
            c=sqlite3.connect(backup)
            self.assertEqual(c.execute('select x from t').fetchone()[0],7); c.close()

class UpdaterHardeningTests(unittest.TestCase):
    def test_protected_files_are_not_extracted_even_to_staging(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); archive = root / 'protected.zip'; dest = root / 'out'; dest.mkdir()
            with zipfile.ZipFile(archive, 'w') as zf:
                zf.writestr('KOManager.exe', 'new')
                zf.writestr('updater.exe', 'attacker-replacement')
                zf.writestr('portable.mode', 'bad')
                zf.writestr('UserData/data/keep.db', 'bad')
            safe_extract(archive, dest)
            self.assertEqual((dest / 'KOManager.exe').read_text(), 'new')
            self.assertFalse((dest / 'updater.exe').exists())
            self.assertFalse((dest / 'portable.mode').exists())
            self.assertFalse((dest / 'UserData').exists())

    def test_manifest_rejects_invalid_version(self):
        from updater import load_manifest
        # Manifest validation is tested without network through the shared validator.
        from app.services.update_client import validate_manifest
        m={'schema_version':1,'version':'not-a-version','asset':{'url':'https://example.com/a.zip','sha256':'a'*64,'size':10}}
        with self.assertRaises(ValueError):
            validate_manifest(m)

    def test_wait_for_health_signal_observes_marker(self):
        from updater import wait_for_health_signal
        class FinishedProcess:
            def poll(self): return None
        with tempfile.TemporaryDirectory() as td:
            marker = Path(td) / 'health.ok'
            marker.write_text('ok')
            self.assertTrue(wait_for_health_signal(marker, FinishedProcess(), timeout=1))

    def test_rollback_restores_previous_application(self):
        from updater import rollback_install
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); install=root/'install'; rollback=root/'rollback'
            install.mkdir(); rollback.mkdir()
            (install/'KOManager.exe').write_text('broken')
            (install/'updater.exe').write_text('keep-updater')
            (rollback/'KOManager.exe').write_text('working')
            (rollback/'_internal').mkdir(); (rollback/'_internal'/'lib.dll').write_text('old-lib')
            rollback_install(install, rollback)
            self.assertEqual((install/'KOManager.exe').read_text(), 'working')
            self.assertEqual((install/'updater.exe').read_text(), 'keep-updater')
            self.assertEqual((install/'_internal'/'lib.dll').read_text(), 'old-lib')


if __name__ == '__main__':
    unittest.main()
