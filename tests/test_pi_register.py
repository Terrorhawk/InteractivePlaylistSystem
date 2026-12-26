import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('pi_register', Path(__file__).resolve().parents[1]/'raspberry-pi/register.py')
register = importlib.util.module_from_spec(spec)
spec.loader.exec_module(register)


class RegistrationTests(unittest.TestCase):
    def test_https_only(self):
        for url in ('http://example.org', 'https://user:pass@example.org', 'https://example.org/\nother'):
            with self.assertRaises(ValueError):
                register.validate_url(url)
        self.assertEqual(register.validate_url('https://example.org/'), 'https://example.org')

    def test_apply_persists_identity_and_server(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with patch.multiple(register, ROOT=root, DEVICE=root/'id', STATE=root/'state',
                                SERVER=root/'server', CONFIG=root/'config', JOURNAL=root/'journal'):
                change = dict(new_id='abc', new_state={'secret':'test'}, new_url='https://example.org')
                register.apply(change)
                self.assertEqual((root/'id').read_text().strip(), 'abc')
                self.assertEqual(json.loads((root/'state').read_text())['secret'], 'test')
                self.assertEqual((root/'server').read_text().strip(), 'https://example.org')
                self.assertEqual(json.loads((root/'journal').read_text())['phase'], 'applied')

    def test_cleanup_only_deletes_when_requested(self):
        with tempfile.TemporaryDirectory() as d, patch.object(register, 'request') as request:
            journal = Path(d)/'journal'
            with patch.object(register, 'JOURNAL', journal):
                journal.write_text('test')
                register.cleanup({'old_secret':'secret'}, False)
                request.assert_not_called()
                self.assertFalse(journal.exists())
                journal.write_text('test')
                register.cleanup(dict(old_url='https://old.example', old_id='abc', old_secret='secret'), True)
                request.assert_called_once_with('https://old.example/api/monitor/v1/abc/unenroll', {}, 'secret')
