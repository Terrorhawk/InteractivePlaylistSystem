import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('pi_restore', Path(__file__).resolve().parents[1]/'raspberry-pi/restore_state.py')
restore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(restore)


class ProfileStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.connections = root/'etc'
        self.legacy = root/'legacy'
        self.saved = root/'saved'
        for key, value in [('CONNECTIONS', self.connections), ('LEGACY', self.legacy), ('SAVED', self.saved)]:
            p = patch.object(restore, key, value)
            p.start()
            self.addCleanup(p.stop)

    def symlink(self):
        try:
            self.connections.symlink_to(self.legacy, target_is_directory=True)
        except OSError as error:
            self.skipTest('Directory symlinks unavailable: '+type(error).__name__)

    def test_migrate_symlink_and_restore(self):
        self.legacy.mkdir()
        (self.legacy/'home.nmconnection').write_text('legacy')
        self.symlink()
        restore.migrate_profiles()
        self.assertFalse(self.connections.is_symlink())
        self.assertEqual((self.saved/'home.nmconnection').read_text(), 'legacy')
        (self.connections/'home.nmconnection').unlink()
        restore.restore_profiles()
        self.assertEqual((self.connections/'home.nmconnection').read_text(), 'legacy')

    def test_merge_temporary_fix_and_legacy(self):
        self.legacy.mkdir()
        self.connections.mkdir()
        (self.legacy/'old.nmconnection').write_text('old')
        (self.connections/'new.nmconnection').write_text('new')
        restore.migrate_profiles()
        self.assertEqual(len(restore.profiles(self.saved)), 2)
        (self.connections/'old.nmconnection').unlink()
        restore.snapshot_profiles()
        self.assertFalse((self.saved/'old.nmconnection').exists())

    def test_link_cannot_erase_saved_profiles(self):
        self.saved.mkdir()
        (self.saved/'safe.nmconnection').write_text('safe')
        self.legacy.mkdir()
        self.symlink()
        with self.assertRaises(RuntimeError):
            restore.snapshot_profiles()
        self.assertTrue((self.saved/'safe.nmconnection').exists())
